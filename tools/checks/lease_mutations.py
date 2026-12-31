#!/usr/bin/env python3
"""Mutation runs for the deployment lease (A-71) and the emergency cleanup's guards (0.8-04),
offline only.

Each mutation weakens one safeguard in a scratch copy of the repository and runs the unit tests
that should catch it. A mutation is *detected* when those tests fail; the run fails if any
mutation survives. Mutations marked `moto` need the fake cloud (the `adapters` CI job); without
moto they are reported as not run and the run fails unless `--stdlib-only` is given.

    python tools/checks/lease_mutations.py [--only NAME] [--stdlib-only] [--shard K/N] [--list-shard K/N]

`--shard K/N` runs the K-th of N disjoint parts (backlog 0.8-75): mutation i, in the declared order,
belongs to part (i mod N) + 1, so the N parts together are exactly the list, each mutation once.
CI runs each part on its own runner and fails if any part fails.
"""

from __future__ import annotations

import argparse
import importlib.util
import os
import queue
import shutil
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, replace
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
LEASE = "lifecycle/pdr_lifecycle/lease.py"
CLEANUP = "lifecycle/pdr_lifecycle/cleanup.py"
CLI = "tools/lifecycle/cleanup.py"
BREAKGLASS = "tools/lifecycle/breakglass.py"
CAMPAIGN = "tools/lifecycle/campaign.py"
SUPERVISE = "tools/lifecycle/supervise.py"
PUBLICATION = "tools/security/publication.py"
COMPARE_AWS = "tools/contract/compare_aws.py"


@dataclass(frozen=True)
class Mutation:
    name: str
    path: str
    old: str  # must occur exactly once
    new: str
    tests: tuple[str, ...]
    moto: bool = False
    also: tuple[tuple[str, str], ...] = ()  # further (old, new) edits in the same file, applied in order


LEASE_TESTS = ("tests.test_lease",)
GUARD_TESTS = ("tests.test_cleanup.GuardTest",)
CAMPAIGN_PURE = ("tests.test_campaign.PureTest", "tests.test_campaign.SuperviseTest")
CAMPAIGN_STAGES = ("tests.test_campaign.StageTest",)

BG_TESTS = ("tests.test_breakglass",)
WD_TESTS = ("tests.test_watchdog_lease",)

MUTATIONS = [
    # --- break-glass wrapper (D-80; document 24) ------------------------------------------------------
    Mutation("breakglass-expired-authorization-accepted", BREAKGLASS, "    if not nb <= now < exp:", "    if False:", BG_TESTS),
    Mutation("breakglass-any-command-accepted", BREAKGLASS,
             "if not command or not any(command[:len(p)] == p for p in prefixes):", "if False:", BG_TESTS),
    Mutation("breakglass-operator-not-checked", BREAKGLASS, '    if name != auth["operator"]:', "    if False:", BG_TESTS),
    Mutation("breakglass-campaign-role-accepted", BREAKGLASS, "    if FORBIDDEN_ROLES.match(name):", "    if False:", BG_TESTS),
    Mutation("breakglass-runs-despite-a-held-lease", BREAKGLASS,
             '            raise Refused(f"the lease is held: {exc}") from exc',
             '            rec = {"history": [{"event": "ignored"}], "generation": 0}', BG_TESTS),
    Mutation("breakglass-no-intent-before-the-command", BREAKGLASS,
             'lease.intent(f"breakglass {auth[\'id\']}: {\' \'.join(args.command)[:150]}", min_remaining_s=MIN_REMAINING_S)',
             "pass", BG_TESTS),
    Mutation("breakglass-lease-loss-ignored", BREAKGLASS, "        lost.set()", "        pass", BG_TESTS),
    Mutation("breakglass-no-timeout", BREAKGLASS, "deadline = boot() + args.timeout", "deadline = boot() + 3600", BG_TESTS),
    Mutation("breakglass-no-renewal-after-resume", BREAKGLASS,
             "                self.lease.renew()\n                event[\"lease\"] = \"renewed after resume\"",
             "                event[\"lease\"] = \"renewed after resume\"", BG_TESTS),
    Mutation("breakglass-command-outlives-the-wrapper", BREAKGLASS,
             "    ctypes.CDLL(None, use_errno=True).prctl(1, signal.SIGTERM)  # PR_SET_PDEATHSIG", "    pass", BG_TESTS),
    Mutation("breakglass-orphan-started", BREAKGLASS, "if os.getppid() != int(sys.argv[1]):", "if False:", BG_TESTS),
    # --- campaign controller (D-80, document 22) --------------------------------------------------
    Mutation("campaign-plan-allows-deletes", CAMPAIGN, 'if actions != ["create"]:', "if False:", CAMPAIGN_PURE),
    Mutation("campaign-plan-ignores-tags", CAMPAIGN, "if isinstance(tags, dict) and (", "if False and (", CAMPAIGN_PURE),
    Mutation("campaign-image-tags-accepted", CAMPAIGN, "if not IMAGE.match(str(v))]", "if False]", CAMPAIGN_PURE),
    Mutation("campaign-cost-guard-never-stops", CAMPAIGN,
             'state = "stop" if projected >= STOP_FRACTION * limit else "ok"', 'state = "ok"', CAMPAIGN_PURE),
    Mutation("campaign-lease-shorter-than-run-jobs", CAMPAIGN,
             "LEASE_TTL_S = sum(JOB_TIMEOUT_S[j] for j in RUN_JOBS_WITHOUT_LEASE) + QUEUE_MARGIN_S", "LEASE_TTL_S = 900",
             CAMPAIGN_PURE),
    Mutation("supervisor-ignores-lease-loss", SUPERVISE, "if lost.is_set():", "if False:", CAMPAIGN_PURE),
    Mutation("supervisor-ignores-cancellation", SUPERVISE, "elif cancel.is_set():", "elif False:", CAMPAIGN_PURE),
    Mutation("supervisor-forgets-started-operations", SUPERVISE,
             "return [{\"address\": a, \"operation\": v} for a, v in sorted(self.started.items()) if a not in self.completed]",
             "return []", CAMPAIGN_PURE),
    Mutation("campaign-report-clean-without-audit", CAMPAIGN,
             'clean = stages["destroy"].get("outcome") == "success" and stages["audit"].get("outcome") == "success"',
             'clean = stages["destroy"].get("outcome") == "success"', CAMPAIGN_STAGES, moto=True),
    Mutation("campaign-concurrent-deployments", CAMPAIGN, "    if active:\n", "    if False:\n", CAMPAIGN_STAGES,
             moto=True),
    Mutation("campaign-apply-without-intent", CAMPAIGN, 'lease.intent("terraform apply", MIN_VALIDITY_S)', "pass",
             CAMPAIGN_STAGES, moto=True),
    Mutation("campaign-destroy-ignores-terraform-lock", CAMPAIGN, "if lock is not None:", "if False:", CAMPAIGN_STAGES,
             moto=True),
    Mutation("campaign-evidence-deleted-unverified", CAMPAIGN, "    keep = True\n", "    keep = False\n", CAMPAIGN_STAGES,
             moto=True),
    Mutation("campaign-clean-despite-kept-evidence", CAMPAIGN,
             '        return "evidence retained", "destroyed"\n', '        return "evidence retained", "audited-clean"\n',
             CAMPAIGN_STAGES, moto=True),
    Mutation("campaign-smoke-leaves-executions-running", CAMPAIGN, "        stop_executions(ctx, sfn, started)\n",
             "        pass\n", CAMPAIGN_STAGES, moto=True),
    # --- 0.8-73: the independent audit reads the campaign roles from IAM, not from the state --------
    Mutation("audit-roles-not-listed", CAMPAIGN,
             "roles, role_errors = campaign_roles(ctx.session, entry.name_prefix)", "roles, role_errors = [], {}",
             CAMPAIGN_STAGES, moto=True),
    Mutation("audit-roles-listing-error-ignored", CAMPAIGN,
             'return [], {"iam": f"{type(exc).__name__}: {error_code(exc) or exc}"[:500]}', "return [], {}",
             CAMPAIGN_PURE),
    Mutation("audit-roles-match-every-campaign", CAMPAIGN,
             'if r["RoleName"].startswith(name_prefix + "-")]', 'if r["RoleName"].startswith("pdr-")]',
             CAMPAIGN_STAGES, moto=True),
    # --- lease: acquisition and takeover --------------------------------------------------------
    Mutation("expiry-alone-authorizes-takeover", LEASE,
             "if external is not True and not proven_inactive_by_runtime(rec, now):", "if False:", LEASE_TESTS),
    Mutation("unexpired-lease-taken-over", LEASE, "if not expired(rec, now):", "if False:", LEASE_TESTS),
    Mutation("active-holder-ignored", LEASE, "if external is False:", "if False:", LEASE_TESTS),
    Mutation("no-clock-skew-allowance", LEASE, "seconds=bound + SKEW_S", "seconds=bound", LEASE_TESTS),
    Mutation("create-not-conditional", LEASE,
             'self._write(self._record_for(None, 1, "acquired", now), create=True)',
             'self._write(self._record_for(None, 1, "acquired", now), if_match="*")', LEASE_TESTS),
    # --- lease: ownership -----------------------------------------------------------------------
    Mutation("ambiguous-write-adopts-another-owner", LEASE,
             '(cur[0].get("holder") or {}).get("owner_id") == self.holder.owner_id and \\\n'
             '                        cur[0].get("generation") == rec["generation"]', "True", LEASE_TESTS),
    Mutation("adopt-without-owner-check", LEASE,
             'h.get("owner_id") != ownership["owner_id"] or \\', "False or \\", LEASE_TESTS),
    Mutation("adopt-without-generation-check", LEASE,
             'rec.get("generation") != ownership["generation"]:', "False:", LEASE_TESTS),
    Mutation("lost-lease-still-writable", LEASE,
             'if self._etag is None or self._lost:\n                raise LeaseLost("not held")\n            now',
             "now", LEASE_TESTS),
    # --- lease: deadline, outage, heartbeat -----------------------------------------------------
    Mutation("deadline-from-response-not-send", LEASE,
             "self._deadline = sent + self.ttl_s - self.safety_s", "self._deadline = self.monotonic() + self.ttl_s",
             LEASE_TESTS),
    Mutation("outage-never-becomes-loss", LEASE, "if self.monotonic() >= self._deadline:\n                    self._lost",
             "if False:\n                    self._lost", LEASE_TESTS),
    Mutation("held-ignores-deadline", LEASE,
             "return self._etag is not None and not self._lost and self.monotonic() < self._deadline",
             "return self._etag is not None and not self._lost", LEASE_TESTS),
    Mutation("intent-ignores-remaining-validity", LEASE,
             'self._update("intent", intent=operation)\n        if self.remaining() < min_remaining_s:',
             'self._update("intent", intent=operation)\n        if False:', LEASE_TESTS),
    Mutation("heartbeat-never-reports-loss", LEASE, "self.on_lost(self.lost_reason)", "pass", LEASE_TESTS),
    Mutation("release-as-delete-marker-free", LEASE,
             'rec.update(status="released", released_at=_iso(now), outcome=outcome, intent=None)',
             'rec.update(released_at=_iso(now), outcome=outcome, intent=None)', LEASE_TESTS),
    # --- cleanup: pure guards -------------------------------------------------------------------
    Mutation("force-unlock-of-a-young-lock", CLEANUP, "now: dt.datetime, min_age_s: int = 3600)",
             "now: dt.datetime, min_age_s: int = 0)", GUARD_TESTS),
    Mutation("force-unlock-with-runs-in-progress", CLEANUP, "    if other_runs:\n", "    if False:\n", GUARD_TESTS),
    Mutation("f1-family-prefix-not-checked", CLEANUP,
             'if not (m["family"] == entry.name_prefix or m["family"].startswith(entry.name_prefix + "-")):',
             "if False:", GUARD_TESTS),
    Mutation("f1-tags-not-checked", CLEANUP,
             "if tags.get(PROJECT_KEY) != PROJECT or tags.get(DEPLOYMENT_KEY) != entry.deployment_id:\n"
             '        return "task definition is not tagged', 'if False:\n        return "task definition is not tagged',
             GUARD_TESTS),
    Mutation("f1-account-not-checked", CLEANUP, 'if m["region"] != REGION or m["account"] != account:',
             'if m["region"] != REGION:', GUARD_TESTS),
    # --- cleanup: against the fake cloud --------------------------------------------------------
    # Both protections of the state bucket (its own check and the protected-name pattern) at once:
    # either alone is covered by the other (defense in depth), so removing one is an equivalent mutant.
    Mutation("state-bucket-not-protected", CLEANUP,
             'if r.kind == "bucket" and (name == state_bucket or name.startswith(STATE_BUCKET_PREFIX)):',
             "if False:", ("tests.test_cleanup.CleanupTest.test_11_protected_set_even_with_campaign_tags",), True,
             (("(pdr-tfstate-|pdr-watchdog", "(pdr-watchdog"),)),
    Mutation("default-vpc-not-protected", CLEANUP, 'return "inside a default VPC (D1)"', "return None",
             ("tests.test_cleanup.CleanupTest.test_10_foreign_permanent_and_default_vpc_resources_are_never_touched",),
             True),
    Mutation("tags-alone-authorize-a-bucket", CLEANUP,
             'a.inconsistencies.append(f"{r.key()}: name does not start with the registry\'s prefix")\n'
             "            continue", "pass",
             ("tests.test_cleanup.CleanupTest.test_s3_tags_alone_never_authorize_a_delete",
              "tests.test_cleanup.CleanupTest.test_s3_tags_alone_never_authorize_a_delete_without_state"), True),
    Mutation("execute-acts-beyond-the-plan", CLEANUP,
             'return [f"not in the plan: {k}" for k in sorted(set(keys) - set(plan["eligible"]))]', "return []",
             ("tests.test_cleanup.CleanupTest.test_18_eligible_set_larger_than_plan",), True),
    Mutation("no-intent-before-a-delete", CLEANUP,
             'self._guard(f"delete {r.key()}")', "pass",
             ("tests.test_cleanup.CleanupTest.test_lease_lost_mid_sweep_stops_every_later_delete",
              "tests.test_cleanup.CleanupTest.test_s3_outage_stops_new_deletes"), True),
    Mutation("lease-loss-swallowed-in-sweep", CLEANUP,
             "except (leases.LeaseLost, leases.LeaseUnavailable, DeadlineReached):\n                    raise",
             "except DeadlineReached:\n                    raise",
             ("tests.test_cleanup.CleanupTest.test_lease_lost_mid_sweep_stops_every_later_delete",), True),
    Mutation("registry-status-moves-backwards", CLEANUP,
             "STATUS_ORDER.index(new) > STATUS_ORDER.index(cur)",
             "True", ("tests.test_cleanup.GuardTest.test_registry_status_never_moves_backwards",)),
    Mutation("work-stopped-before-the-lock-check", CLI,
             "        ex.stop_work(targets)\n        if init is not None:", "        if init is not None:",
             ("tests.test_cleanup.CleanupTest.test_15_terraform_lock_is_never_released_young",), True,
             (("        # Terraform state lock first", "        ex.stop_work(targets)\n        # Terraform state lock first"),)),
]


# The watchdog's mutations (D-79; document 21, section 10, test 19), restored after a merge of
# 2026-12-11 dropped them from main. Appended here, not inserted at the head of the list.
WATCHDOG = "lifecycle/pdr_lifecycle/watchdog.py"
MUTATIONS += [
    # --- watchdog (D-79; document 21, section 10, test 19) ------------------------------------------
    Mutation("watchdog-acts-without-the-lease", WATCHDOG, "rec = lease.acquire()",
             "rec = {'generation': 0, 'history': [{'event': 'skipped'}]}", WD_TESTS),
    Mutation("watchdog-ignores-running-executions", WATCHDOG, "    if execs or tasks:", "    if False:", WD_TESTS),
    Mutation("watchdog-ignores-recent-tasks", WATCHDOG,
             "if r.state in STARTING or r.started_at is None or (now - r.started_at).total_seconds() < window_s:",
             "if False:", WD_TESTS),
    Mutation("watchdog-undated-task-is-old", WATCHDOG,
             "if r.state in STARTING or r.started_at is None or (now - r.started_at).total_seconds() < window_s:",
             "if r.state in STARTING or (r.started_at is not None and (now - r.started_at).total_seconds() < window_s):",
             WD_TESTS),
    Mutation("watchdog-unreadable-signal-is-no-activity", WATCHDOG,
             'return Assessment(chosen, f"read-failed: step functions: {type(exc).__name__}: {exc}", found)',
             "execs = []", WD_TESTS, also=(("    tasks = recent_tasks(", "    execs = locals().get('execs', [])\n    tasks = recent_tasks("),)),
    Mutation("watchdog-acts-despite-listing-errors", WATCHDOG, "    if inv.errors:", "    if False:", WD_TESTS),
    Mutation("watchdog-unknown-default-vpcs-ignored", WATCHDOG,
             'return Assessment(blocked=f"read-failed: default VPCs: {type(exc).__name__}: {exc}", findings=found)',
             "vpcs = set()", WD_TESTS),
    Mutation("watchdog-no-protected-set", WATCHDOG, "        if why:", "        if False:", WD_TESTS),
    Mutation("watchdog-no-action-limit", WATCHDOG, "if plan.calls >= ACTION_LIMIT:", "if False:", WD_TESTS),
    Mutation("watchdog-no-intent-before-call", WATCHDOG,
             "lease.intent(op, min_remaining_s=MIN_REMAINING_S)", "pass", WD_TESTS),
    Mutation("watchdog-continues-after-lease-loss", WATCHDOG,
             "                plan.leases[d] += f\"; lost before {r.key()}\"\n                break",
             "                plan.leases[d] += f\"; lost before {r.key()}\"\n                continue", WD_TESTS),
    Mutation("watchdog-dry-run-acts", WATCHDOG, "            if plan.mode != \"act\":\n                plan.would_act",
             "            if False:\n                plan.would_act", WD_TESTS),
    Mutation("watchdog-no-reassessment-under-the-lease", WATCHDOG,
             "        a = assess(session, dep, now, plan.mode, state_bucket=state_bucket, window_s=window_s)",
             "        a = pre", WD_TESTS),
    Mutation("watchdog-no-time-reserve", WATCHDOG, "deadline - monotonic() < TIME_RESERVE_S", "False", WD_TESTS),
    Mutation("watchdog-ecs-window-unbounded", WATCHDOG, "    if not lo <= v <= hi:", "    if False:", WD_TESTS),
    Mutation("watchdog-policy-wider-than-the-code", "infra/terraform/modules/iam-guardrails/main.tf",
             '"elasticloadbalancing:DeleteLoadBalancer", "ec2:ReleaseAddress"]',
             '"elasticloadbalancing:DeleteLoadBalancer", "ec2:ReleaseAddress", "ec2:DeleteVpc"]',
             ("tests.test_watchdog_lease.PolicyCrossCheckTest",)),
    Mutation("watchdog-holder-bound-not-the-lambda-timeout", WATCHDOG, "MAX_RUNTIME_S = 120", "MAX_RUNTIME_S = 60",
             ("tests.test_watchdog_lease.PolicyCrossCheckTest",)),
    Mutation("watchdog-acts-without-a-store", WATCHDOG, "    if store is None:", "    if False:", WD_TESTS),
]

# D-125 (0.8-111): the lakehouse against its catalog, the lock's connection, the isolation, the frozen dataset (0.8-112).
CHECK, STEP, FROZEN = "adapters/pdr_adapters/lakehouse_check.py", "adapters/pdr_adapters/step.py", "tools/inputs/frozen_dataset.py"
CHECK_TESTS, FROZEN_TESTS = ("tests.test_lakehouse_check",), ("tests.test_frozen_dataset",)
MUTATIONS += [
    Mutation("d125-missing-files-pass", CHECK, 'if not after["ok"]:', "if False:", CHECK_TESTS),
    Mutation("d125-other-size-passes", CHECK, 'elif r["current"] and size != r["size"]:', 'elif r["current"] and size is None:', CHECK_TESTS),
    Mutation("d125-changes-appended-after-a-loss", CHECK, "    if lost:\n", "    if False:\n", CHECK_TESTS),
    Mutation("d125-unchecked-change-tables", CHECK, 'if before.get("error"):', "if False:", CHECK_TESTS),
    Mutation("d125-check-result-ignored", STEP, "finish(FAILURE if why and code == OK else code, **extra)", "finish(code, **extra)", CHECK_TESTS),
    Mutation("d125-lost-lock-ignored", STEP, "            if lock.lost():\n                stop(unlocked)", "            if False:\n                stop(unlocked)", CHECK_TESTS),
    Mutation("d125-lost-lock-at-the-end-ignored", STEP, "        if lock.lost():  # also", "        if False:  # also", CHECK_TESTS),
    Mutation("d125-frozen-manifest-not-reviewed", FROZEN, "if digest != reviewed_sha256:", "if False:", FROZEN_TESTS),
    Mutation("d125-frozen-content-not-read", FROZEN, "n, bad = content(path, str(f.get(\"resource_type\")))", "n, bad = f.get(\"resources\"), []", FROZEN_TESTS),
    Mutation("d125-frozen-extra-file", FROZEN, "sorted(present - set(files))", "()", FROZEN_TESTS),
]

# A-81: the persistent image registry is protected by name (as well as by its permanent tag and IAM),
# and deploy accepts only a valid digest record of it.
IMAGE_DIGESTS = "tools/lifecycle/image_digests.py"
DIGEST_TESTS = ("tests.test_image_digests",)
MUTATIONS += [
    Mutation("cleanup-image-registry-unprotected", CLEANUP, "|pdr-boundary|pdr-images/)", "|pdr-boundary)", GUARD_TESTS),
    Mutation("digests-tag-accepted", IMAGE_DIGESTS, 'DIGEST = re.compile(r"^sha256:[0-9a-f]{64}$")',
             'DIGEST = re.compile(r"^.+$")', DIGEST_TESTS),
    Mutation("digests-critical-accepted", IMAGE_DIGESTS, 'or scan.get("critical") != 0:', ":", DIGEST_TESTS),
    Mutation("digests-provenance-optional", IMAGE_DIGESTS, "attestation.differences(said if isinstance(said, dict) else {}, want)", "()",
             DIGEST_TESTS),
    Mutation("digests-campaign-repository-accepted", IMAGE_DIGESTS,
             'if img.get("repository") != f"pdr-images/{name}":', "if False:", DIGEST_TESTS),
    Mutation("digests-unused-image-accepted", IMAGE_DIGESTS, "for name in sorted(set(images) - set(needed)):",
             "for name in ():", DIGEST_TESTS),
    Mutation("digests-account-from-record", IMAGE_DIGESTS, "if not ACCOUNT.match(account) or region != REGION:",
             "if False:", DIGEST_TESTS),
    Mutation("campaign-digest-release-mismatch-accepted", CAMPAIGN,
             'if persistent and record.get("release") != a.release:', "if False:", CAMPAIGN_STAGES, moto=True),
    Mutation("campaign-persistent-registry-not-required", CAMPAIGN,
             '"require_persistent_images": True}', '"require_persistent_images": False}', CAMPAIGN_STAGES, moto=True),
]


# W4: the state bucket's lease statements, evaluated by tests/test_lease_write_policy.py, and the
# lease code's refusal to send an unconditional write.
LEASE_TPL = "infra/terraform/modules/budget-guardrails/lease-protection.json.tftpl"
W4_TESTS = ("tests.test_lease_write_policy",)
MUTATIONS += [
    Mutation("w4-policy-blind-write", LEASE_TPL, '"Condition": {"Null": {"s3:if-match": "true", "s3:if-none-match": "true"}}',
             '"Condition": {"Null": {"s3:if-match": "true", "s3:if-none-match": "false"}}', W4_TESTS),
    Mutation("w4-policy-wildcard-if-match", LEASE_TPL, '{"StringEquals": {"s3:if-match": "*"}}',
             '{"StringEquals": {"s3:if-match": "never"}}', W4_TESTS),
    Mutation("w4-policy-if-none-match-any-value", LEASE_TPL, '"Null": {"s3:if-none-match": "false"}, ', "", W4_TESTS,
             also=(('"StringNotEquals": {"s3:if-none-match": "*"}', '"StringEquals": {"s3:if-none-match": "never"}'),)),
    Mutation("w4-policy-version-removal", LEASE_TPL, '"Action": ["s3:DeleteObject", "s3:DeleteObjectVersion"]',
             '"Action": ["s3:DeleteObject"]', W4_TESTS),
    Mutation("w4-policy-denies-the-protocol", LEASE_TPL, '"Condition": {"Null": {"s3:if-match": "true", "s3:if-none-match": "true"}}',
             '"Condition": {"Null": {"s3:if-match": "true"}}', W4_TESTS),
    Mutation("lease-code-sends-unconditional-writes", LEASE, "        if not kw:\n            raise ValueError",
             "        if False:\n            raise ValueError", W4_TESTS),
]

# A-77 (one campaign lease across the jobs), A-78 (audited-clean only when the independent audit
# agrees) and the owner's financial controls for the second planned execution (2026-12-11).
TEMPLATE = "infra/github/templates/campaign.yml"
TEMPLATE_TESTS = ("tests.test_campaign_template",)
A78_REGISTRY_TESTS = ("tests.test_cleanup.GuardTest",)
WATCHDOG_A78 = "lifecycle/pdr_lifecycle/watchdog.py"
MUTATIONS += [
    Mutation("a77-run-job-ignores-the-lease-window", CAMPAIGN, '            check_handoff(ctx, f"starting {name}")\n',
             "", CAMPAIGN_STAGES, moto=True),
    Mutation("a77-export-ignores-the-lease-window", CAMPAIGN, '    check_handoff(ctx, "the export")',
             "    pass", CAMPAIGN_STAGES, moto=True),
    Mutation("a77-window-without-the-safety-margin", CAMPAIGN,
             '"valid_until": iso(expires - dt.timedelta(seconds=LEASE_SAFETY_S))', '"valid_until": iso(expires)',
             CAMPAIGN_STAGES, moto=True),
    Mutation("a77-window-margin-ignored", CAMPAIGN, "left >= MIN_VALIDITY_S,", "left >= 0,", CAMPAIGN_STAGES, moto=True),
    Mutation("a77-template-window-not-passed", TEMPLATE,
             '--deployment-id "$DEPLOYMENT_ID" --lease-valid-until "$LEASE_VALID_UNTIL" --state-bucket "$STATE_BUCKET" --out out',
             '--deployment-id "$DEPLOYMENT_ID" --state-bucket "$STATE_BUCKET" --out out', TEMPLATE_TESTS),
    Mutation("a78-refused-deploy-leaves-a-lease", CAMPAIGN, 'ctx.guard("registry allows a new deployment", not (why',
             'ctx.guard("registry allows a new deployment", True or not (why', CAMPAIGN_STAGES, moto=True),
    Mutation("a78-unresolved-deployment-accepted", CAMPAIGN, "    if open_:\n", "    if False:\n", CAMPAIGN_STAGES,
             moto=True),
    Mutation("a78-demotion-impossible", CLEANUP, '        return cur == "audited-clean"', "        return False",
             A78_REGISTRY_TESTS),
    Mutation("a78-demotion-from-any-status", CLEANUP, '        return cur == "audited-clean"', "        return True",
             A78_REGISTRY_TESTS),
    Mutation("a78-registry-history-dropped", CLEANUP, 'entries[0].setdefault("history", []).append(', "[].append(",
             A78_REGISTRY_TESTS),
    Mutation("a78-watchdog-ignores-audit-failed", WATCHDOG_A78, '        if dep.status == "audited-clean":',
             '        if dep.status not in ("active", "destroyed"):', WD_TESTS),
    Mutation("a78-reconcile-trusts-a-failed-audit", CAMPAIGN, '    if a.audit_result == "success":',
             '    if a.audit_result != "":', CAMPAIGN_STAGES, moto=True),
    Mutation("a78-report-ignores-the-demotion", CAMPAIGN,
             '== "consistent" and not stages["reconcile"].get("registry")', '== "consistent" and True',
             CAMPAIGN_STAGES, moto=True),
    Mutation("a78-report-ignores-the-agreement", CAMPAIGN,
             'and stages["audit"].get("agreement") == "consistent" and not', "and not", CAMPAIGN_STAGES, moto=True),
    Mutation("a78-template-reconcile-always-skipped", TEMPLATE, "&& needs.audit.result != 'success'",
             "&& needs.audit.result == 'never'", TEMPLATE_TESTS),
    Mutation("a78-audit-reads-one-page", "lifecycle/pdr_lifecycle/inventory.py",
             '_pages(rds, "describe_db_instance_automated_backups", "DBInstanceAutomatedBackups")',
             'rds.describe_db_instance_automated_backups().get("DBInstanceAutomatedBackups", [])',
             ("tests.test_lifecycle.InventoryPaginationTest",)),
    Mutation("gate-third-execution-allowed", CAMPAIGN, "a.execution in (1, 2),", "a.execution in (1, 2, 3),",
             CAMPAIGN_PURE),
    Mutation("gate-hours-unchecked", CAMPAIGN, "hours is not None and hours <= MAX_FIRST_EXECUTION_HOURS,", "True,",
             CAMPAIGN_PURE),
    Mutation("gate-projection-unchecked", CAMPAIGN, "projection is not None and projection <= allocation_usd,", "True,",
             CAMPAIGN_PURE),
    Mutation("gate-billing-lowers-e1", CAMPAIGN, "max(execution_cost_estimate(hours), billed_usd or 0.0)",
             "(billed_usd or execution_cost_estimate(hours))", CAMPAIGN_PURE),
    Mutation("gate-audit-not-required", CAMPAIGN, '("independent audit completed and agrees", audit.get("outcome") == "success"',
             '("independent audit completed and agrees", True', CAMPAIGN_PURE),
    Mutation("gate-cost-per-hour-understated", CAMPAIGN, "EXTRA_HOUR_USD, PLANNED_HOURS = 1.08, 0.10, 3.0",
             "EXTRA_HOUR_USD, PLANNED_HOURS = 1.08, 0.09, 3.0", CAMPAIGN_PURE),
]

# --- 0.8-74 (D-102): the cumulative financial control of the second execution ----------------------
C74_TESTS = ("tests.test_campaign.CumulativeFinanceTest",)
C86_TESTS = ("tests.test_campaign.RunBudgetTest",)
C86_DEPLOY = ("tests.test_campaign.StageTest.test_c86_deploy_requires_the_run_budget",)
C86_SMOKE = ("tests.test_campaign.StageTest.test_c86_smoke_refuses_without_a_recorded_run_budget",)
MUTATIONS += [
    Mutation("c74-earlier-spend-ignored", CAMPAIGN, "prior_usd=round(sum(max(g, booked(cov)) for g, cov in groups) + booked(set(earlier) - covered), 2),",
             "prior_usd=0.0,", C74_TESTS),
    Mutation("c74-billing-lowers-earlier-spend", CAMPAIGN, "max(g, booked(cov)) for g, cov in groups) + booked(",
             "g for g, cov in groups) + booked(", C74_TESTS),
    Mutation("c74-open-candidate-accepted", CAMPAIGN, "    if still_open:\n",
             "    if False:\n", C74_TESTS),
    Mutation("c74-global-reserve-ignored", CAMPAIGN, "global_free_usd=round(total - reserve_global, 2),",
             "global_free_usd=total,", C74_TESTS),
    Mutation('c74-net-ledger-accepted', CAMPAIGN, '    if ledger.get("basis") != "gross":\n',
             '    if False:\n', C74_TESTS),
    # 0.8-86: the run budget (preflight), recorded by the deploy, read by the in-run guard; cleanup never needs it
    Mutation("c86-guard-ignores-the-run-budget", CAMPAIGN,
             'limit = costs["allocation_usd"] if limit_usd is None else limit_usd', 'limit = costs["allocation_usd"]', C86_TESTS),
    Mutation("c86-reserve-not-held-back", CAMPAIGN, "limit = round(room - RESERVE_USD, 2)", "limit = round(room, 2)", C86_TESTS),
    Mutation("c86-earlier-candidates-ignored", CAMPAIGN, 'b["cap_campaign"] - b["prior_usd"] - spent', 'b["cap_campaign"] - spent',
             C86_TESTS),
    Mutation("c86-first-execution-not-counted", CAMPAIGN, "spent = e1 if execution == 2 else 0.0", "spent = 0.0", C86_TESTS),
    Mutation("c86-less-than-one-execution-admitted", CAMPAIGN, "ok = limit is not None and limit >= EXECUTION_USD_AT_3H",
             "ok = limit is not None", C86_TESTS),
    Mutation("c86-infinite-limit-accepted", CAMPAIGN, "and math.isfinite(x) and x >= 0", "and x >= 0", C86_TESTS),
    Mutation("c86-deploy-without-the-run-budget", CAMPAIGN, 'ctx.guard("run budget from the preflight", run_limit is not None,',
             'ctx.guard("run budget from the preflight", True,', C86_DEPLOY, moto=True),
    Mutation("c86-smoke-without-the-run-budget", CAMPAIGN, 'ctx.guard("run budget recorded", limit is not None,',
             'ctx.guard("run budget recorded", True,', C86_SMOKE, moto=True),
]

# --- 0.8-24: the workload's external inputs (the deploy fetches and uploads, the smoke checks before any task) ---
INPUTS_TOOL, INPUTS_STEP = "tools/inputs/campaign.py", "adapters/pdr_adapters/inputs.py"
C24 = "tests.test_campaign.StageTest.test_c24_"
MUTATIONS += [
    Mutation("c24-changed-input-accepted", INPUTS_TOOL, 'if len(data) != entry["bytes"] or digest != entry["sha256"]:', "if False:",
             (C24 + "a_missing_or_changed_input_stops_the_deploy_before_anything_exists",), moto=True),
    Mutation("c24-smoke-ignores-the-checksum-on-s3", INPUTS_TOOL, 'if head.get("ChecksumSHA256") != _b64(digest):', "if False:",
             (C24 + "smoke_starts_nothing_without_the_locked_inputs",), moto=True),
    Mutation("c24-failed-upload-ignored", CAMPAIGN, 'raise Recovery(f"workload inputs not uploaded: {exc}") from exc', "pass",
             (C24 + "a_failed_upload_goes_to_recovery_with_the_lease_held",), moto=True),
    Mutation("c24-step-starts-without-inputs-on-aws", INPUTS_STEP, 'if plat == "aws" and step in STEP_INPUTS', "if False and step in STEP_INPUTS",
             ("tests.test_pdr_step.WorkingCopyTest.test_c24_on_aws_a_step_with_inputs_needs_them_before_upstream_runs",)),
    Mutation("c93-incompatible-database-processed", CAMPAIGN, "    if problem:\n        raise Recovery(problem)\n", "",
             ("tests.test_campaign.StageTest.test_c93_a_database_that_refuses_wal2json_ends_the_deploy_before_the_inputs",), moto=True),
    Mutation("c1-provider-keys-stored-as-pem", "adapters/pdr_adapters/smart_keys.py", "{c: key_init.compact(k) for c, k in keys.items()}",
             "bundle", ("tests.test_smart_keys.StoreTest.test_c1_the_keys_of_every_provider_fit_one_secret_and_come_back",), moto=True),
    Mutation("c24-manifest-checksum-ignored-in-the-step", INPUTS_STEP, 'if sha256(data) != entry["sha256"]:', "if False:",
             ("tests.test_pdr_step.WorkingCopyTest.test_c24_on_aws_a_step_with_inputs_needs_them_before_upstream_runs",)),
]

# --- F-12: NAT gateways and VPC endpoints (no ec2:Vpc key; the code keeps them, fail closed) --------
F12_TESTS = ("tests.test_f12_nat_endpoint", "tests.test_watchdog_lease")
MUTATIONS += [
    Mutation("f12-unknown-vpc-accepted", CLEANUP, "    if r.kind in VPC_BOUND and not r.attrs.get(\"vpc_id\"):",
             "    if False:", F12_TESTS),
    Mutation("f12-unknown-default-vpcs-treated-as-none", WATCHDOG,
             "why = protected_reason(r, state_bucket, default_vpcs) or vpc_bound_reason(",
             "why = protected_reason(r, state_bucket, default_vpcs or set()) or vpc_bound_reason(", F12_TESTS),
    Mutation("f12-vpc-of-the-deployment-unchecked", WATCHDOG,
             "    if r.attrs.get(\"vpc_id\") not in deployment_vpcs:", "    if False:", F12_TESTS),
    Mutation("f12-name-prefix-unchecked", WATCHDOG,
             "    if not name_prefix or not (name == name_prefix or name.startswith(name_prefix + \"-\")):",
             "    if False:", F12_TESTS),
    Mutation("f12-missing-name-prefix-accepted", WATCHDOG,
             "    if not name_prefix or not (name ==", "    if name_prefix and not (name ==", F12_TESTS),
    Mutation("f12-name-prefix-without-separator", WATCHDOG,
             "name.startswith(name_prefix + \"-\")", "name.startswith(name_prefix)", F12_TESTS),
    Mutation("f12-default-vpc-counted-as-the-deployments", WATCHDOG,
             "                       and not protected_reason(r, state_bucket, default_vpcs)}", "                       }",
             F12_TESTS),
    Mutation("f12-name-prefix-not-passed", WATCHDOG, "state_bucket, vpcs, dep.name_prefix)", "state_bucket, vpcs)",
             F12_TESTS),
]

# --- ADR 0014 (rc.2): inventory fail-closed rules, deploy states, version contract, scan wait --------
INVENTORY = "lifecycle/pdr_lifecycle/inventory.py"
D2_TESTS = ("tests.test_inventory_d2",)
D5_TESTS = ("tests.test_campaign.DeployStateTest",)
MUTATIONS += [
    Mutation("adr0014-s3-access-denied-read-as-untagged", INVENTORY,
             'if exc.response["Error"]["Code"] not in ("NoSuchTagSet", "NoSuchTagSetError"):',
             'if exc.response["Error"]["Code"] not in ("NoSuchTagSet", "NoSuchTagSetError", "AccessDenied"):', D2_TESTS),
    Mutation("adr0014-watchdog-by-name-only", INVENTORY,
             "if expected and len(parts) >= 7 and role == f\"arn:{parts[1]}:iam::{parts[4]}:{expected}\":",
             "if expected:", D2_TESTS),
    Mutation("adr0014-watchdog-impostor-skipped", INVENTORY,
             "    raise UnverifiedProtected(f\"function {name} is in the protected name space",
             "    return None\n    raise UnverifiedProtected(f\"function {name} is in the protected name space", D2_TESTS),
    Mutation("adr0014-guardrails-topic-tags-read", INVENTORY,
             'if t["TopicArn"].rsplit(":", 1)[-1].startswith(PROTECTED_TOPIC_SPACE):', "if False:", D2_TESTS),
    Mutation("adr0014-guardrails-topic-by-prefix-only", INVENTORY,
             "if len(parts) == 6 and parts[0] == \"arn\" and parts[2] == \"sns\" and parts[3] == region and name in PROTECTED_TOPICS:",
             "if name.startswith(PROTECTED_TOPIC_SPACE):", D2_TESTS),
    Mutation("adr0014-guardrails-topic-any-region", INVENTORY,
             "and parts[3] == region and name in PROTECTED_TOPICS:", "and name in PROTECTED_TOPICS:", D2_TESTS),
    Mutation("adr0014-guardrails-topic-impostor-skipped", INVENTORY,
             "    raise UnverifiedProtected(f\"topic {name} is in the protected name space",
             "    return {}\n    raise UnverifiedProtected(f\"topic {name} is in the protected name space", D2_TESTS),
    Mutation("adr0014-untagged-prefix-bucket-ignored", INVENTORY,
             "if tags or not (self.prefix and b[\"Name\"].startswith(self.prefix + \"-\")):", "if True:", D2_TESTS),
    Mutation("adr0014-pre-apply-claimed-on-doubt", CAMPAIGN,
             'return ("failed before apply", []) if not why else ("unknown", why)', 'return "failed before apply", why',
             D5_TESTS),
    Mutation("adr0014-apply-log-ignored", CAMPAIGN, 'if (records / "deploy/apply.log").exists():', "if False:", D5_TESTS),
    Mutation("adr0014-missing-flag-read-as-false", CAMPAIGN,
             'started = (rec.get("apply_started"), out.get("apply_started"))',
             'started = (rec.get("apply_started", False) or False, out.get("apply_started", False) or False)', D5_TESTS),
    Mutation("adr0014-flag-not-written-before-apply", CAMPAIGN,
             '        ctx.job_output({"deployment_id": dep, "apply_started": True})\n', "",
             ("tests.test_campaign.StageTest.test_d5_apply_failed_or_interrupted_still_refuses_the_export",), moto=True),
    Mutation("c104-collection-errors-ignored", COMPARE_AWS, "for x in smoke.get(\"evidence_errors\", []):", "for x in []:",
             ("tests.test_contract_aws.InconclusiveTest",)),
    Mutation("c104-bound-conditions-ignored", COMPARE_AWS, "if now.get(k) != v}:", "if False}:", ("tests.test_contract_aws.DifferentTest",)),
    Mutation("c104-retries-ignored", COMPARE_AWS, " or run.get(\"retries\") or ", " or ", ("tests.test_contract_aws.InconclusiveTest",)),
    Mutation("c104-problems-do-not-count", COMPARE_AWS, "\"inconclusive\" if r[\"problems\"] else ", "",
             ("tests.test_contract_aws.InconclusiveTest",)),
    Mutation("d117-check-ignored", PUBLICATION, "        if problems:\n            raise Withheld(", "        if False:\n            raise Withheld(",
             ("tests.test_publication.RefusalTest",)),
    Mutation("d117-known-values-not-searched", PUBLICATION, "if any(form in data for form in encodings(value))]", "if False]",
             ("tests.test_publication.RefusalTest",)),
    Mutation("d117-any-file-passes-as-a-job-record", PUBLICATION, "        k in forms and _has_form(v, forms[k]) for k, v in doc.items())",
             "        True for k, v in doc.items())", ("tests.test_publication.CleanupTest",)),
    Mutation("d117-withheld-records-fail-the-cleanup", CAMPAIGN, "if stage not in CLEANUP_STAGES and EXIT[outcome] == 0:",
             "if EXIT[outcome] == 0:",
             ("tests.test_campaign.StageTest.test_d117_a_failing_sanitizer_withholds_the_records_and_never_the_cleanup",), moto=True),
    Mutation("d117-records-written-into-the-artifact", CAMPAIGN, 'publication.private_dir("pdr-stage-")', "Path(args.out)",
             ("tests.test_campaign.StageTest.test_d117_a_failing_sanitizer_withholds_the_records_and_never_the_cleanup",), moto=True),
    Mutation("adr0014-rc-zero-accepted", "tools/release/versions.json",
             '"candidate": "^v[0-9]+\\\\.[0-9]+\\\\.[0-9]+-rc\\\\.[1-9][0-9]*$"',
             '"candidate": "^v[0-9]+\\\\.[0-9]+\\\\.[0-9]+-rc\\\\.[0-9]+$"', ("tests.test_versions",)),
    Mutation("adr0014-scan-wait-retries-access-denied", "tools/release/ecr_scan_wait.py",
             'TRANSIENT_ERRORS = {"ScanNotFoundException", "ThrottlingException"}',
             'TRANSIENT_ERRORS = {"ScanNotFoundException", "ThrottlingException", "AccessDeniedException"}',
             ("tests.test_ecr_scan_wait",)),
    Mutation("adr0014-scan-wait-unbounded", "tools/release/ecr_scan_wait.py", "BACKOFF = (5, 10, 20, 30)",
             "BACKOFF = (5, 10, 20, 60)", ("tests.test_ecr_scan_wait",)),
    Mutation("adr0014-prepin-window-widened", "tools/release/prepin.py", "WINDOW = 200", "WINDOW = 400", ("tests.test_prepin",)),
    Mutation("cleanup-empty-handoff-read-as-unsalted", CLEANUP,
             'or not isinstance(plan.get("hashes"), list):', 'or not plan.get("hashes"):', ("tests.test_cleanup_handoff",)),
    Mutation("cleanup-empty-handoff-salt-unchecked", CLEANUP,
             'if not plan["hashes"] and plan.get("check") != _keyed(salt, hashlib.sha256(b"").hexdigest()):',
             "if False:", ("tests.test_cleanup_handoff",)),
    Mutation("cleanup-handoff-count-unchecked", CLEANUP,
             'if plan.get("eligible_count") != len(plan["hashes"]):', "if False:", ("tests.test_cleanup_handoff",)),
    Mutation("cleanup-keyed-allowed-keys-iterates-assessment", CLEANUP,
             "keys = a.keys()\n    return {k for k in keys if salt", "return {k for k in a if salt", ("tests.test_cleanup_handoff",)),
    Mutation("cleanup-keyed-path-end-to-end", CLEANUP,
             "keys = a.keys()\n    return {k for k in keys if salt", "return {k for k in a if salt",
             ("tests.test_cleanup.CleanupTest.test_03a_keyed_handoff_as_in_cleanup_yml",), moto=True),
    Mutation("cleanup-handoff-hash-keeps-the-account", CLEANUP,
             'return _keyed(salt, ACCOUNT_IN_KEY.sub("<account>", key))', "return _keyed(salt, key)", ("tests.test_cleanup_handoff",)),
    Mutation("prepin-reads-the-run-conclusion", "tools/release/prepin.py",
             "ok = any(scenario_verified(gh, r) for r in runs)", 'ok = any(r.get("conclusion") == "success" for r in runs)',
             ("tests.test_prepin",)),
    Mutation("prepin-verify-job-optional", "tools/release/prepin.py",
             "return bool(jobs) and all(", "return all(", ("tests.test_prepin",)),
    Mutation("simulate-context-keeps-the-placeholder", "tools/checks/iam_simulate.py",
             "values = [x.replace(M.A, account) for x in values]", "values = values", ("tests.test_iam_simulate",)),
    Mutation("adr0014-allocation-reset-per-candidate", "tools/release/candidate.py",
             "if round(cap + prior, 2) > ceiling:", "if False:", ("tests.test_candidate", "tests.test_prepin")),
]

# ADR 0015 S-1 (D-97): evidence retention is effective and the registry follows the observation.
S1_CAMPAIGN = ("tests.test_campaign.StageTest",)
MUTATIONS += [
    Mutation("s1-empty-evidence-bucket-kept", CAMPAIGN,
             "    if keep and evid and all(C.bucket_is_empty(s3, r.id) for r in evid):\n",
             "    if False:\n", S1_CAMPAIGN, moto=True),
    Mutation("s1-kept-bucket-stays-in-the-state", CAMPAIGN,
             "                retained_ok = retain_in_state(ctx)\n", "                retained_ok = True\n", S1_CAMPAIGN, moto=True),
    Mutation("s1-status-from-the-intention", CAMPAIGN,
             "    kept = [r.id for r in evid if keep and C.bucket_exists(s3, r.id)]\n",
             "    kept = [r.id for r in evid if keep]\n", S1_CAMPAIGN, moto=True),
    Mutation("s1-cleanup-audited-clean-with-evidence", CLI,
             'status = "audited-clean" if v == "clean" and not evidence_left else',
             'status = "audited-clean" if v == "clean" else',
             ("tests.test_cleanup.CleanupTest.test_06b_retained_evidence_outside_the_state_is_closed_by_cleanup",), True),
    Mutation("s1-cleanup-refuses-evidence-outside-the-state", CLEANUP,
             "and r.kind not in CLOSED_LIST and not is_evidence_bucket(r, entry.name_prefix):",
             "and r.kind not in CLOSED_LIST:",
             ("tests.test_cleanup.CleanupTest.test_06b_retained_evidence_outside_the_state_is_closed_by_cleanup",), True),
    Mutation("s1-cleanup-empty-evidence-bucket-kept", CLI,
             "        if keep_evidence and evidence and all(C.bucket_is_empty(s3, r.id) for r in evidence):\n",
             "        if False:\n", ("tests.test_cleanup.CleanupTest.test_02_execute_then_verify_is_clean_and_releases_the_lease",), True),
]


# C1 rc.3 cycle 1: the RDS-managed master secret is accepted only with its association proven.
RDS_SECRET = ("tests.test_rds_managed_secret",)
MUTATIONS += [
    Mutation("rds-secret-accepted-by-name", CLEANUP,
             '    if r.attrs.get("owning_service") != "rds" or r.tags.get("aws:secretsmanager:owningService") != "rds":\n',
             '    if False:\n', RDS_SECRET),
    Mutation("rds-secret-instance-not-checked", CLEANUP,
             '    if len(dbs) != 1:\n', '    if False:\n', RDS_SECRET),
    Mutation("rds-secret-instance-name-not-checked", CLEANUP,
             '    if not _named_ok(dbs[0], prefix):\n', '    if False:\n', RDS_SECRET),
    Mutation("rds-secret-master-link-not-checked", CLEANUP,
             '    if not r.attrs.get("arn") or dbs[0].attrs.get("master_secret_arn") != r.attrs["arn"]:\n',
             '    if False:\n', RDS_SECRET),
    Mutation("rds-secret-made-eligible", CLEANUP,
             '                a.waits.append((s, "RDS-managed master secret of a deployment instance: removed by RDS with it"))\n',
             '                a.eligible.append(r)\n', RDS_SECRET),
]

TOPIC_PROBE = ("tests.test_cleanup_topic_probe",)
MUTATIONS += [
    Mutation("topic-probe-missing", CLI, '            if k == "topic":\n', '            if False:\n', TOPIC_PROBE),
    Mutation("topic-probe-first-page-only", CLI, '                    if not page.get("NextToken"):\n',
             '                    if True:\n', TOPIC_PROBE),
    Mutation("topic-probe-any-topic", CLI,
             '                    if any(t.get("TopicArn") == item.id for t in page.get("Topics", [])):\n',
             '                    if page.get("Topics"):\n', TOPIC_PROBE),
]

# 0.8-70 (cleanup execute 49459007598): a campaign role left in the state is residual, in the
# cleanup verify and the campaign destroy alike; the plan leaves roles to terraform destroy.
ROLES_LEFT = ("tests.test_roles_left",)
ROLES_LEFT_CLEANUP = ("tests.test_cleanup.CleanupTest.test_07a_roles_left_in_the_state_are_never_audited_clean",)
ROLES_LEFT_CAMPAIGN = ("tests.test_campaign.StageTest.test_destroy_with_roles_left_in_the_state_is_not_audited_clean",)
MUTATIONS += [
    Mutation("roles-left-never-found", CLEANUP, '            for item in state or [] if item.kind == "role"]\n',
             '            for item in state or [] if False]\n', ROLES_LEFT),
    Mutation("roles-left-planned-as-inconsistent", CLEANUP, '            if item.kind in ("task-definition", "role"):',
             '            if item.kind in ("task-definition",):', ROLES_LEFT),
    Mutation("roles-left-ignored-by-verify", CLI, "    residual += roles\n", "", ROLES_LEFT_CLEANUP, moto=True),
    Mutation("roles-left-ignored-by-campaign-destroy", CAMPAIGN,
             '    audit = {**audit, "residual": audit["residual"] + roles, "roles_left": roles}\n',
             '    audit = {**audit, "roles_left": roles}\n', ROLES_LEFT_CAMPAIGN, moto=True),
]

# D-125 (0.8-109, 0.8-110): what the security gate refuses, and who signed what is deployed.
EXCEPTIONS, SCAN, SOURCES = "tools/security/exceptions.py", "tools/security/scan.py", "tools/security/sources.py"
OBSERVE, ATTESTATION, CANDIDATE = "tools/security/observe.py", "tools/release/attestation.py", "tools/release/candidate.py"
GATE_TESTS = ("tests.test_security_scan",)
MUTATIONS += [
    Mutation("d125-kev-ignored", SCAN, 'if not (f["exploited"] or blocking(f)):', "if not blocking(f):", GATE_TESTS),
    Mutation("d125-unknown-severity-passes", SCAN, '("Negligible", "Low", "Medium", "High")', '("Negligible", "Low", "Medium", "High", "Unknown")', GATE_TESTS),
    Mutation("d125-failed-scan-passes", SCAN, "not (blocked or bad or failures)", "not (blocked or bad)", GATE_TESTS),
    Mutation("d125-library-without-version-passes", SCAN, "    return [{**c, \"files\": sorted(c[\"files\"])", "    gaps = []\n    return [{**c, \"files\": sorted(c[\"files\"])", GATE_TESTS),
    Mutation("d125-unexplained-code-passes", SCAN, "    if silent:\n", "    if False:\n", GATE_TESTS),
    Mutation("d125-silent-database-passes", SCAN, "gaps += without_data(", "_ = without_data(", GATE_TESTS),
    Mutation("d125-database-swapped", SCAN, 'if S.database(raw, now) != asked["scanner"]:', "if False:", GATE_TESTS),
    Mutation("d125-canary-ignored", SOURCES, "if not expected or missing:", "if not expected:", GATE_TESTS),
    Mutation("d125-old-sources-accepted", SOURCES, "if age > MAX_AGE:", "if False:", GATE_TESTS),
    Mutation("d125-kev-file-changed", SOURCES, 'if hashlib.sha256(data).hexdigest() != said["sha256"]:', "if False:", GATE_TESTS),
    Mutation("d125-risk-accepted-in-operation", EXCEPTIONS, "if context == OPERATION and", "if False and", GATE_TESTS),
    Mutation("d125-exception-without-limit", EXCEPTIONS, "if expires - approved > VALIDITY:", "if False:", GATE_TESTS),
    Mutation("d125-exception-survives-kev", EXCEPTIONS, 'if finding.get("exploited") and', "if False and", GATE_TESTS),
    Mutation("d125-replaced-file-hidden", OBSERVE, 'if debian.get(_bare(p)) == md5.get(p, "")', "if _bare(p) in debian", GATE_TESTS),
    Mutation("d125-certificate-not-compared", ATTESTATION, "return best, differences(best, want)", "return best, []", ("tests.test_attestation",)),
    Mutation("d125-verifier-refusal-ignored", ATTESTATION, "if r.returncode:", "if False:", ("tests.test_attestation",)),
    Mutation("d125-manifest-not-the-digest", IMAGE_DIGESTS, 'if not isinstance(manifest, str) or f"sha256:', 'if False and f"sha256:', DIGEST_TESTS),
    Mutation("d125-architecture-not-checked", IMAGE_DIGESTS, 'if img.get("architecture") not in architectures:', "if False:", DIGEST_TESTS),
    Mutation("d125-provenance-not-asked-again", CANDIDATE, '(verify_images or attestation.check_record)(images)', "[]", ("tests.test_candidate.FullCheckTest",)),
    Mutation("d125-disabled-input-admitted", CANDIDATE, 'add("operational artifacts", not bad,', 'add("operational artifacts", True,', ("tests.test_candidate.FullCheckTest",)),
    Mutation("d125-log-cut-before-sanitizing", CAMPAIGN, "    text = Sanitizer(publication.live_values()).text(text)\n    if len(text) <= limit:\n        return text\n",
             "    text = Sanitizer(publication.live_values()).text(text[-limit:])\n    if len(text) <= limit:\n        return text\n", ("tests.test_campaign.PureTest",)),
]

# D-126 (0.8-115): merging and operating are two decisions, and the first never stands for the second.
INTEGRATION, GATE = "tools/security/integration.py", "tools/release/gate.py"
MERGE, RELEASE = ("tests.test_security_integration",), ("tests.test_release_gate",)
MUTATIONS += [
    Mutation("d126-new-finding-merged", INTEGRATION, "        if k not in before:\n", "        if False:\n", MERGE),
    Mutation("d126-unreviewed-finding-merged", INTEGRATION, "        elif k not in baseline:\n            out.append(f\"NOT REVIEWED",
             "        elif k not in baseline:\n            continue\n            out.append(f\"NOT REVIEWED", MERGE),
    Mutation("d126-worse-finding-merged", INTEGRATION, "elif why := worse(o, baseline[k]) or worse(o, before[k]):\n            out.append(f\"WORSE {what}",
             "elif why := \"\":\n            out.append(f\"WORSE {what}", MERGE),
    Mutation("d126-location-ignored", INTEGRATION, '"artifact", "architecture", "location")', '"artifact", "architecture")', MERGE),
    Mutation("d126-wider-use-merged", INTEGRATION, "    reasons += expanded(uses(base, components), uses(head, components))\n", "", MERGE),
    Mutation("d126-databases-not-compared", INTEGRATION, "or asked[0] != asked[1]:", "or False:", MERGE),
    Mutation("d126-incomplete-inventory-merged", INTEGRATION, 'out += [f"{name}: incomplete inventory: {x}" for x in p["failures"]]', "pass", MERGE),
    Mutation("d126-baseline-grows-alone", INTEGRATION, "    more = added(had, known)\n", "    more = []\n", MERGE),
    Mutation("d126-evidence-not-hashed", INTEGRATION, 'if hashlib.sha256(data).hexdigest() != e["sha256"]:', "if False:", MERGE),
    Mutation("d126-occurrence-without-evidence", INTEGRATION, "or k not in proven:\n", "or False:\n", MERGE),
    Mutation("d126-anyones-review", INTEGRATION, 'r.get("login") == owner', "True", MERGE),
    Mutation("d126-review-of-another-commit", INTEGRATION, 'if mine[-1].get("commit_id") != sha:', "if False:", MERGE),
    Mutation("d126-controls-changed-quietly", INTEGRATION, "    if controls:\n", "    if False:\n", MERGE),
    Mutation("d126-security-tests-removed-quietly", INTEGRATION, "    if gone:\n", "    if False:\n", MERGE),
    Mutation("d126-review-beats-a-rejection", INTEGRATION, '"REJECTED" if reasons else "REVIEW REQUIRED" if missing', '"REVIEW REQUIRED" if missing', MERGE),
    Mutation("d126-operation-called-clear", INTEGRATION, '"BLOCKED" if found or baseline or reasons', '"BLOCKED" if reasons', MERGE),
    Mutation("d126-scanner-reads-a-configuration", SCAN, '"scan", "source", "--config", NO_CONFIG,', '"scan", "source",', MERGE),
    Mutation("d126-grype-runs-in-the-repository", SCAN, "env=env, cwd=empty)", "env=env)", GATE_TESTS),
    Mutation("d126-installer-imports-from-the-change", "tools/security/install.sh", "python3 -I -m venv", "python3 -m venv", MERGE),
    Mutation("d126-grype-refuses-the-configuration", SCAN, '"none.yaml"', '"none"', GATE_TESTS),
    Mutation("d126-paths-after-the-options", SCAN, "ap.parse_intermixed_args(argv)", "ap.parse_args(argv)", GATE_TESTS),
    Mutation("d126-osv-canary-ignored", SCAN, "    if not any(OSV_CANARY[1] in f[\"ids\"]", "    if False and not any(OSV_CANARY[1] in f[\"ids\"]", MERGE),
    Mutation("d126-unknown-manifest-ignored", SCAN, "if OTHER_MANIFEST.search(p)]:", "if False]:", MERGE),
    Mutation("d126-merge-check-stands-for-operation", GATE, '("ci", "operational-security")', '("ci", "security")', MERGE),
    Mutation("d126-operation-on-another-commit", GATE, "                and r[\"head_sha\"] == commit and", "                and", MERGE),
    Mutation("d126-pull-request-run-counts", GATE, 'r["event"] in ("push", "workflow_dispatch")]', "True]", MERGE),
    Mutation("d126-release-without-the-full-gate", GATE, 'add("operational security", *operational(gh, commit))', 'add("operational security", True, "")', RELEASE),
    Mutation("d126-candidate-without-the-full-gate", CANDIDATE, 'add("operational security", *gate.operational(gh, commit))', 'add("operational security", True, "")', MERGE),
    Mutation("d126-release-signature-not-asked", GATE, "(verify_images or attestation.check_record)(doc)", "[]", RELEASE),
    Mutation("d126-release-with-other-images", GATE, 'mine[0].get("release") != version or mine[0].get("status") != "consumed"', "False", RELEASE),
    Mutation("d126-simulated-validation-counts", ATTESTATION, 'said["accepted"] is True and said["simulated"] is False', 'said["accepted"] is True', RELEASE),
]


# Backlog 0.8-75: the StageTest tests that fail with each mutation, measured on 2026-12-16 (each mutation
# applied in a private copy, the whole StageTest run, every failing test kept). A mutation keeps every
# test that detected it, not one. A StageTest mutation missing here runs the whole StageTest (fail-safe);
# tests/test_mutation_shards.py checks that every named test exists.
STAGE_DETECTORS = {
    'a77-export-ignores-the-lease-window': (
        'test_a77_export_refuses_outside_the_window',
    ),
    'a77-run-job-ignores-the-lease-window': (
        'test_a77_a_run_job_mutates_only_inside_the_window',
    ),
    'a77-window-margin-ignored': (
        'test_a77_a_run_job_mutates_only_inside_the_window',
    ),
    'a77-window-without-the-safety-margin': (
        'test_a77_deploy_hands_the_lease_window_to_the_run_jobs',
    ),
    'a78-reconcile-trusts-a-failed-audit': (
        'test_a78_reconcile_demotes_when_the_audit_did_not_confirm',
        'test_a_campaign_role_missing_from_the_state_fails_the_independent_audit',
    ),
    'a78-refused-deploy-leaves-a-lease': (
        'test_a77_a_run_job_mutates_only_inside_the_window',
        'test_a77_deploy_hands_the_lease_window_to_the_run_jobs',
        'test_a77_destroy_adopts_and_never_acquires',
        'test_a77_destroy_refuses_a_lease_taken_over',
        'test_a77_export_refuses_outside_the_window',
        'test_a77_no_other_holder_while_the_run_jobs_work',
        'test_a78_no_new_deployment_while_an_earlier_one_is_not_audited_clean',
        'test_a78_reconcile_demotes_when_the_audit_did_not_confirm',
        'test_a78_reconcile_leaves_a_confirmed_result_alone',
        'test_a_campaign_role_missing_from_the_state_fails_the_independent_audit',
        'test_a_failed_apply_goes_to_recovery_with_the_lease_held',
        'test_a_plan_that_deletes_is_never_applied',
        'test_cancellation_during_apply',
        'test_checksum_mismatch_keeps_the_evidence',
        'test_d5_a_resource_left_by_a_pre_apply_failure_is_still_found',
        'test_d5_apply_failed_or_interrupted_still_refuses_the_export',
        'test_d5_failure_before_apply_is_recorded_and_cleaned_by_the_usual_path',
        'test_deploy_refuses_while_another_deployment_is_active',
        'test_deploy_registers_leases_and_applies_the_checked_plan',
        'test_deploy_with_the_persistent_registry_record',
        'test_destroy_never_fights_another_holder',
        'test_destroy_never_force_unlocks',
        'test_destroy_removes_everything_and_releases_the_lease',
        'test_destroy_with_roles_left_in_the_state_is_not_audited_clean',
        'test_failed_export_keeps_the_evidence_bucket_and_the_deployment_unclean',
        'test_failed_export_with_an_empty_evidence_bucket_destroys_everything',
        'test_lease_loss_during_apply_interrupts_terraform',
        'test_lease_lost_before_apply_means_no_apply',
        'test_partial_or_interrupted_export_keeps_the_evidence',
        'test_retention_that_cannot_leave_the_state_skips_terraform_and_keeps_the_evidence',
        'test_smoke_cancelled_stops_its_execution',
        'test_smoke_refuses_without_the_state_bucket_and_without_the_state_machine',
    ),
    'a78-report-ignores-the-agreement': (
        'test_a78_report_is_not_clean_after_a_demotion_or_a_disagreement',
        'test_report_is_clean_only_when_destroy_and_audit_agree',
    ),
    'a78-report-ignores-the-demotion': (
        'test_a78_report_is_not_clean_after_a_demotion_or_a_disagreement',
        'test_report_is_clean_only_when_destroy_and_audit_agree',
    ),
    'a78-unresolved-deployment-accepted': (
        'test_a78_no_new_deployment_while_an_earlier_one_is_not_audited_clean',
    ),
    'audit-roles-match-every-campaign': (
        'test_a_campaign_role_missing_from_the_state_fails_the_independent_audit',
        'test_d5_failure_before_apply_is_recorded_and_cleaned_by_the_usual_path',
        'test_destroy_removes_everything_and_releases_the_lease',
        'test_failed_export_with_an_empty_evidence_bucket_destroys_everything',
    ),
    'audit-roles-not-listed': (
        'test_a_campaign_role_missing_from_the_state_fails_the_independent_audit',
    ),
    'campaign-apply-without-intent': (
        'test_lease_lost_before_apply_means_no_apply',
    ),
    'campaign-clean-despite-kept-evidence': (
        'test_checksum_mismatch_keeps_the_evidence',
        'test_d5_a_resource_left_by_a_pre_apply_failure_is_still_found',
        'test_destroy_result_follows_the_observation',
        'test_failed_export_keeps_the_evidence_bucket_and_the_deployment_unclean',
        'test_partial_or_interrupted_export_keeps_the_evidence',
        'test_retention_that_cannot_leave_the_state_skips_terraform_and_keeps_the_evidence',
    ),
    'campaign-concurrent-deployments': (
        'test_deploy_refuses_while_another_deployment_is_active',
    ),
    'campaign-destroy-ignores-terraform-lock': (
        'test_destroy_never_force_unlocks',
    ),
    'campaign-digest-release-mismatch-accepted': (
        'test_deploy_refuses_a_record_for_another_release_or_with_k6',
    ),
    'campaign-evidence-deleted-unverified': (
        'test_d5_a_resource_left_by_a_pre_apply_failure_is_still_found',
        'test_failed_export_keeps_the_evidence_bucket_and_the_deployment_unclean',
        'test_failed_export_with_an_empty_evidence_bucket_destroys_everything',
        'test_partial_or_interrupted_export_keeps_the_evidence',
        'test_retention_that_cannot_leave_the_state_skips_terraform_and_keeps_the_evidence',
    ),
    'campaign-persistent-registry-not-required': (
        'test_deploy_with_the_persistent_registry_record',
    ),
    'campaign-report-clean-without-audit': (
        'test_report_is_clean_only_when_destroy_and_audit_agree',
    ),
    'campaign-smoke-leaves-executions-running': (
        'test_smoke_cancelled_stops_its_execution',
    ),
    's1-empty-evidence-bucket-kept': (
        'test_a_campaign_role_missing_from_the_state_fails_the_independent_audit',
        'test_failed_export_with_an_empty_evidence_bucket_destroys_everything',
    ),
    's1-kept-bucket-stays-in-the-state': (
        'test_checksum_mismatch_keeps_the_evidence',
        'test_failed_export_keeps_the_evidence_bucket_and_the_deployment_unclean',
        'test_partial_or_interrupted_export_keeps_the_evidence',
        'test_retention_that_cannot_leave_the_state_skips_terraform_and_keeps_the_evidence',
    ),
    's1-status-from-the-intention': (
        'test_destroy_result_follows_the_observation',
    ),
}

MUTATIONS = [
    replace(m, tests=tuple(f"tests.test_campaign.StageTest.{t}" for t in STAGE_DETECTORS[m.name]))
    if m.tests == CAMPAIGN_STAGES and m.name in STAGE_DETECTORS else m
    for m in MUTATIONS
]

def shard(items: list, spec: str | None) -> list:
    """The K-th of N disjoint parts of `items` (declared order, round robin); all of them for None."""
    if spec is None:
        return list(items)
    try:
        k, n = (int(x) for x in spec.split("/"))
    except ValueError:
        raise SystemExit(f"--shard {spec!r}: expected K/N") from None
    if not 1 <= k <= n:
        raise SystemExit(f"--shard {spec!r}: K must be between 1 and N")
    return [m for i, m in enumerate(items) if i % n == k - 1]


def within(items: list, scopes: tuple[str, ...]) -> list:
    """The mutations whose every test is one of `scopes` or inside one of them."""
    return [m for m in items if m.tests and all(any(t == s or t.startswith(s + ".") for s in scopes) for t in m.tests)]


def tracked_and_new() -> list[str]:
    """The repository's own files: tracked, plus untracked ones that are not ignored."""
    out = subprocess.run(["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"], cwd=ROOT,
                         capture_output=True, check=True).stdout.decode()
    return [p for p in out.split("\0") if p and (ROOT / p).is_file()]


def has_moto() -> bool:
    return importlib.util.find_spec("moto") is not None


def run_tests(tests: tuple[str, ...], work: Path) -> bool:
    """True when the tests pass in the copy `work`."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("AWS_")}
    # 0.8-90: a copy is reused, and Python accepts a .pyc by the source's size and mtime in whole
    # seconds: a mutant of the same size written in the same second ran the previous mutant's code
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    r = subprocess.run([sys.executable, "-m", "unittest", *tests], cwd=work, env=env,
                       capture_output=True, text=True, timeout=900)
    return r.returncode == 0


def run(m: Mutation, work: Path) -> tuple[bool, float]:
    target = work / m.path
    original = mutated = target.read_text()
    for old, new in ((m.old, m.new), *m.also):
        if mutated.count(old) != 1:
            raise SystemExit(f"{m.name}: the text to mutate occurs {mutated.count(old)} times in {m.path}")
        mutated = mutated.replace(old, new)
    target.write_text(mutated)
    t0 = time.monotonic()
    try:
        passed = run_tests(m.tests, work)
    finally:
        target.write_text(original)
    return not passed, time.monotonic() - t0


def copy_tree(work: Path) -> None:
    for rel in tracked_and_new():  # never provider binaries, caches or toolchains
        (work / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / rel, work / rel)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--only")
    ap.add_argument("--stdlib-only", action="store_true", help="skip the mutations that need moto")
    ap.add_argument("--shard", help="run only part K of N (K/N, 1-based)")
    ap.add_argument("--list-shard", metavar="K/N", help="print the names in part K of N and exit")
    ap.add_argument("--within", help="comma-separated test modules or classes: run only the mutations whose "
                                     "tests all lie inside them (the records lane of tools/ci/classify.py)")
    ap.add_argument("--jobs", type=int, default=os.cpu_count() or 1,
                    help="mutations run at the same time, each in its own copy of the tree (default: CPUs)")
    a = ap.parse_args(argv)
    if a.jobs < 1:
        ap.error("--jobs must be at least 1")
    if any(k in os.environ for k in ("AWS_ACCESS_KEY_ID", "AWS_PROFILE", "AWS_SESSION_TOKEN")):
        print("refusing to run with AWS credentials in the environment", file=sys.stderr)
        return 2
    if a.list_shard:
        print("\n".join(m.name for m in shard(MUTATIONS, a.list_shard)))
        return 0
    chosen = [m for m in shard(MUTATIONS, a.shard) if not a.only or m.name == a.only]
    if a.only and not chosen:  # a run that tests nothing proves nothing
        print(f"no mutation named {a.only!r} in this selection", file=sys.stderr)
        return 2
    if a.within:
        chosen = within(chosen, tuple(x for x in a.within.split(",") if x))
        print(f"within {a.within}: {len(chosen)} of {len(MUTATIONS)} mutations")
        if not chosen:
            print("no mutation lies inside these tests", file=sys.stderr)
            return 1
    if a.shard:
        print(f"shard {a.shard}: {len(chosen)} of {len(MUTATIONS)} mutations")
    moto = has_moto()
    runnable = [m for m in chosen if not m.moto or moto]
    jobs = max(1, min(a.jobs, len(runnable)))
    with tempfile.TemporaryDirectory() as tmp:
        # one private copy per worker: a mutation is written into its copy and restored after its
        # run, so two runs never see each other's change
        copies: queue.Queue[Path] = queue.Queue()
        for i in range(jobs):
            work = Path(tmp) / f"repo{i}"
            copy_tree(work)
            copies.put(work)

        def in_copy(fn, arg):
            work = copies.get()
            try:
                return fn(arg, work)
            finally:
                copies.put(work)

        def run_in_copy(m: Mutation) -> tuple[bool, float]:
            return in_copy(run, m)

        with ThreadPoolExecutor(max_workers=jobs) as pool:
            # baseline: every test set must pass unmutated under the same parallel load, so a
            # detection is never a failure that the load or the environment would cause anyway
            sets = sorted({m.tests for m in runnable})
            baseline = {s: pool.submit(in_copy, run_tests, s) for s in sets}
            broken = [s for s, f in baseline.items() if not f.result()]
            for s in broken:
                print(f"BASELINE FAILED  {' '.join(s)} (fails without any mutation)")
            if broken:
                return 1
            futures = {m.name: pool.submit(run_in_copy, m) for m in runnable}
            survived, not_run = [], []
            for m in chosen:  # results in the declared order, whatever order they finish in
                if m.name not in futures:
                    not_run.append(m.name)
                    print(f"not run   {m.name} (needs moto)")
                    continue
                detected, secs = futures[m.name].result()
                print(f"{'detected' if detected else 'SURVIVED'}  {m.name} ({secs:.1f} s)", flush=True)
                if not detected:
                    survived.append(m.name)
    print(f"{len(chosen) - len(survived) - len(not_run)}/{len(chosen)} detected, {len(survived)} survived, "
          f"{len(not_run)} not run (jobs: {jobs})")
    if survived:
        return 1
    return 1 if not_run and not a.stdlib_only else 0

if __name__ == "__main__":
    sys.exit(main())
