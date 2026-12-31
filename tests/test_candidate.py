"""B3 (D-89): the experimental candidate vX.Y.Z-rc.N. Never a release (gate.py refuses it); admitted
only for its listed campaigns, authorized with its own approval row, at its pinned commit, under a
spend cap within those campaigns' allocations, with the security and operational CI gates green."""

from __future__ import annotations

import copy
import json
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

import digest_records

from tools.lifecycle import preflight
from tools.release import attestation, gate
from tools.release import candidate as C

UP = {"version": "v3.9.0", "commit": "7" * 40}
LOCK = json.dumps({"pinned": {"tag": "v3.9.0", "commit": "7" * 40}})
PIN = "c" * 40
INPUTS = json.dumps({"files": {"terminology/x.zip": {"sha256": "1" * 64}}})  # nothing disabled
CAND = {"version": "v0.8.0-rc.1", "release": "v0.8.0", "kind": "experimental", "status": "authorized",
        "campaigns": ["C1-smoke"], "commit": PIN, "required_tests": ["ci-green", "security-scans"],
        "max_authorized_aws_spend_usd": 3, "recorded_aws_spend_usd": 0,
        "cloud_deployment_permitted": "only_with_explicit_authorization", "human_approval_required": True}
GATES = {"releases": [
    {"version": "v0.7.0", "status": "released"},
    {"version": "v0.8.0", "status": "blocked", "required_upstream": UP, "required_previous_release": "v0.7.0",
     "required_tests": ["smoke-test"], "required_evidence": ["cleanup audit"],
     "max_authorized_aws_spend_usd": None, "cloud_deployment_permitted": "only_with_explicit_authorization",
     "human_approval_required": True}], "candidates": [CAND]}
REQ = {"v0.8.0-rc.1": {"tests": {"ci-green": ["ci/checks"], "security-scans": ["ci/security"]}, "evidence": {}}}
APPROVED = "| D-99 | Candidate v0.8.0-rc.1 for C1-smoke | Approved by the owner, 2026-12-13 |\n"
MODEL = {"budget": {"allocations_usd": {"smoke_test": 3, "main_benchmark": 12}},
         "campaigns": [{"id": "C1-smoke", "allocation": "smoke_test"}, {"id": "C2-benchmark", "allocation": "main_benchmark"}]}


class FakeGitHub:
    def __init__(self, conclusion="success"):
        self.conclusion = conclusion

    def latest_run(self, workflow):
        return {"id": 1, "head_sha": PIN, "workflow": workflow}

    def run_at(self, workflow, commit):
        return self.latest_run(workflow)

    def jobs(self, run):
        names = {"ci": ("checks", "security", "operational-security"), "images": ("build (amd64)", "build (arm64)")}
        return [{"name": n, "conclusion": self.conclusion} for n in names.get(run["workflow"], ())]


def committed(_commit, path):
    return {"upstream.lock": LOCK, C.CAMPAIGN_INPUTS: INPUTS}.get(path)


def gates_with(**change) -> dict:
    g = copy.deepcopy(GATES)
    g["candidates"][0].update(change)
    return g


def verifier(pending=""):
    """The record that the verifier has accepted a real publication (D-126); "" when it has."""
    return mock.patch.object(attestation, "not_validated", lambda: pending)


def run(gates=None, commit=PIN, campaign="C1-smoke", approvals=APPROVED, gh=None, images=None, tag=None, verify=lambda doc: [], pending=""):
    with mock.patch.object(gate, "file_at", committed), verifier(pending):
        return C.check("v0.8.0-rc.1", commit, campaign, gh or FakeGitHub(), gates or GATES, REQ, approvals,
                       {"v0.7.0"}, images=images, model=MODEL, tag_of=lambda t: tag, verify_images=verify)


def failed(out) -> dict:
    return {r["condition"]: r["detail"] for r in out["results"] if not r["ok"]}


class NeverAReleaseTest(unittest.TestCase):
    def test_gate_refuses_every_candidate_version(self):
        for v in ("v0.8.0-rc.1", "v0.8.0-rc.9", "v0.8.0-beta", "v0.8.0+x"):
            out = gate.check(v, PIN, None, GATES, {}, APPROVED, {"v0.7.0"})
            self.assertFalse(out["ok"], v)
            self.assertIn("final release version", failed(out))

    def test_the_final_release_still_needs_its_evidence(self):
        # an authorized candidate changes nothing for v0.8.0 itself
        with mock.patch.object(gate, "file_at", committed):
            out = gate.check("v0.8.0", PIN, None, GATES, {}, APPROVED, {"v0.7.0"})
        self.assertFalse(out["ok"])
        self.assertIn("release not blocked", failed(out))
        self.assertIn("human approval recorded", failed(out))

    def test_repository_candidates_are_apart_from_releases(self):
        g = json.loads((ROOT / "release-gates.json").read_text())
        versions = [c["version"] for c in g["candidates"]]
        self.assertEqual(len(versions), len(set(versions)))
        self.assertFalse(set(versions) & {r["version"] for r in g["releases"]})
        self.assertEqual(next(r for r in g["releases"] if r["version"] == "v0.8.0")["status"], "blocked")
        for c in g["candidates"]:
            _cand, problems = C.structure(g, c["version"])
            self.assertEqual(problems, [], c["version"])
            self.assertEqual(C.spend_problems(c), [], c["version"])
            self.assertTrue(c["required_tests"], "a candidate keeps the CI gates")

    def test_repository_rc1_is_not_admitted_until_authorized(self):
        """Before O-2: proposed, unpinned, refused. After the O-2 records (ADR 0011; tests are fixed
        at the pinned commit, so this test holds in both states): authorized only with a full pinned
        commit and its own approval row, for C1-smoke only."""
        g = json.loads((ROOT / "release-gates.json").read_text())
        rc1 = next(c for c in g["candidates"] if c["version"] == "v0.8.0-rc.1")
        self.assertIn(rc1["status"], ("proposed", "authorized", "retired"))
        self.assertEqual(rc1["campaigns"], ["C1-smoke"])
        if rc1["status"] == "retired":
            # ADR 0014: kept as it was (commit, approval row) and never admitted again
            self.assertEqual(rc1["commit"], "da0b69f58f15cb726181a02082862d65e997e622")
            self.assertIsNotNone(C.approval_row((ROOT / "docs/05-approvals.md").read_text(), "v0.8.0-rc.1"))
            ok, msg = preflight.gate_condition(g, "v0.8.0-rc.1", "aws", "C1-smoke")
            self.assertFalse(ok)
            self.assertIn("only an authorized candidate", msg)
        elif rc1["status"] == "proposed":
            self.assertIsNone(rc1["commit"])
            ok, msg = preflight.gate_condition(g, "v0.8.0-rc.1", "aws", "C1-smoke")
            self.assertFalse(ok)
            self.assertIn("only an authorized candidate", msg)
        else:
            self.assertRegex(str(rc1["commit"]), r"^[0-9a-f]{40}$")
            self.assertIsNotNone(C.approval_row((ROOT / "docs/05-approvals.md").read_text(), "v0.8.0-rc.1"))
            self.assertFalse(C.admission(g, "v0.8.0-rc.1", "C2-benchmark", MODEL)[0])


    def test_repository_rc2_proposed_with_a_cumulative_cap(self):
        """ADR 0014: rc.2 is defined at its own commit as proposed with no commit (ADR 0011), and its
        cap leaves out what rc.1 recorded for the same campaign (no reset of the allocation)."""
        g = json.loads((ROOT / "release-gates.json").read_text())
        rc1 = next(c for c in g["candidates"] if c["version"] == "v0.8.0-rc.1")
        rc2 = next(c for c in g["candidates"] if c["version"] == "v0.8.0-rc.2")
        self.assertEqual(rc2["campaigns"], ["C1-smoke"])
        self.assertEqual(rc2["required_tests"], rc1["required_tests"])
        if rc2["status"] == "proposed":
            self.assertIsNone(rc2["commit"])
            self.assertFalse(preflight.gate_condition(g, "v0.8.0-rc.2", "aws", "C1-smoke")[0])
        self.assertLessEqual(round(rc2["max_authorized_aws_spend_usd"] + rc1["recorded_aws_spend_usd"], 2), 3)
        if rc2["status"] != "retired":  # retired: it spends nothing more; its record counts for the later ones
            self.assertEqual(C.spend_problems(rc2, MODEL, g), [])

    def test_repository_rc4_proposed_with_the_balance_left(self):
        """rc.4 is defined at its own commit as proposed with no commit (ADR 0011); its cap is what the
        earlier C1 candidates left of the USD 3 allocation (rc.1, rc.2 and rc.3 recorded)."""
        g = json.loads((ROOT / "release-gates.json").read_text())
        rc3 = next(c for c in g["candidates"] if c["version"] == "v0.8.0-rc.3")
        rc4 = next(c for c in g["candidates"] if c["version"] == "v0.8.0-rc.4")
        self.assertEqual((rc4["campaigns"], rc4["required_tests"]), (["C1-smoke"], rc3["required_tests"]))
        self.assertEqual(rc3["status"], "retired")
        if rc4["status"] == "proposed":
            self.assertIsNone(rc4["commit"])
            self.assertFalse(preflight.gate_condition(g, "v0.8.0-rc.4", "aws", "C1-smoke")[0])
        recorded = sum(c.get("recorded_aws_spend_usd", 0) for c in g["candidates"]
                       if c["version"] in ("v0.8.0-rc.1", "v0.8.0-rc.2", "v0.8.0-rc.3"))  # the earlier ones only
        self.assertLessEqual(round(rc4["max_authorized_aws_spend_usd"] + recorded, 2), 3)
        if rc4["status"] != "retired":  # as rc.2 above: its record counts for the later ones
            self.assertEqual(C.spend_problems(rc4, MODEL, g), [])


    def test_repository_rc4_retired_and_never_reused(self):
        """D-102: rc.4 is retired with its USD 0.25 recorded; the preflight refuses it, and every
        C1 candidate's recorded spend stays within the C1 allocation of the cost model."""
        g = json.loads((ROOT / "release-gates.json").read_text())
        model = json.loads((ROOT / "cost/cost-model.json").read_text())
        rc4 = next(c for c in g["candidates"] if c["version"] == "v0.8.0-rc.4")
        self.assertEqual((rc4["status"], rc4["recorded_aws_spend_usd"]), ("retired", 0.25))
        ok, msg = preflight.gate_condition(g, "v0.8.0-rc.4", "aws", "C1-smoke")
        self.assertFalse(ok)
        self.assertIn("retired", msg)
        c1 = [c for c in g["candidates"] if "C1-smoke" in c["campaigns"]]
        self.assertLessEqual(sum(c["recorded_aws_spend_usd"] for c in c1), model["budget"]["allocations_usd"]["smoke_test"])

    def test_repository_rc5_retired_and_never_reused(self):
        """D-105: rc.5 is retired with its estimate of USD 0.16; rc.1 to rc.5 booked USD 0.68, which
        leaves USD 3.32 of the C1 allocation. A later candidate may take no more than what is left."""
        g = json.loads((ROOT / "release-gates.json").read_text())
        model = json.loads((ROOT / "cost/cost-model.json").read_text())
        by = {c["version"]: c for c in g["candidates"] if "C1-smoke" in c["campaigns"]}
        self.assertEqual((by["v0.8.0-rc.5"]["status"], by["v0.8.0-rc.5"]["recorded_aws_spend_usd"]), ("retired", 0.16))
        ok, msg = preflight.gate_condition(g, "v0.8.0-rc.5", "aws", "C1-smoke")
        self.assertFalse(ok)
        self.assertIn("retired", msg)
        closed = [by[f"v0.8.0-rc.{n}"] for n in range(1, 6)]
        self.assertTrue(all(c["status"] in ("retired", "consumed") for c in closed))
        booked = round(sum(c["recorded_aws_spend_usd"] for c in closed), 2)
        self.assertEqual((booked, round(model["budget"]["allocations_usd"]["smoke_test"] - booked, 2)), (0.68, 3.32))
        self.assertEqual((model["budget"]["allocations_usd"]["total"], model["budget"]["allocations_usd"]["contingency"],
                          model["budget"]["allocations_usd"]["smoke_test"]), (50, 15, 4))

    def test_repository_rc6_retired_and_rc7_may_spend_what_the_allocation_leaves(self):
        """D-107: rc.6 is retired with its estimate of USD 0.14; rc.1 to rc.6 booked USD 0.82."""
        g = json.loads((ROOT / "release-gates.json").read_text())
        allocation = json.loads((ROOT / "cost/cost-model.json").read_text())["budget"]["allocations_usd"]["smoke_test"]
        c1 = [c for c in g["candidates"] if "C1-smoke" in c["campaigns"]]
        by = {c["version"]: c for c in c1}
        self.assertEqual((by["v0.8.0-rc.6"]["status"], by["v0.8.0-rc.6"]["recorded_aws_spend_usd"]), ("retired", 0.14))
        earlier = [c for c in c1 if int(c["version"].rsplit(".", 1)[1]) < 7]
        self.assertEqual((round(sum(c["recorded_aws_spend_usd"] for c in earlier), 2), by["v0.8.0-rc.7"]["max_authorized_aws_spend_usd"]), (0.82, round(allocation - sum(c["recorded_aws_spend_usd"] for c in earlier), 2)))

    def test_repository_rc7_consumed_and_never_run_again(self):
        """D-109: rc.7 ran C1 successfully and is consumed; USD 0.20 booked, USD 1.02 for C1, USD 2.98 left."""
        g = json.loads((ROOT / "release-gates.json").read_text())
        allocation = json.loads((ROOT / "cost/cost-model.json").read_text())["budget"]["allocations_usd"]["smoke_test"]
        by = {c["version"]: c for c in g["candidates"] if "C1-smoke" in c["campaigns"]}
        self.assertEqual((by["v0.8.0-rc.7"]["status"], by["v0.8.0-rc.7"]["recorded_aws_spend_usd"]), ("consumed", 0.2))
        self.assertFalse(preflight.gate_condition(g, "v0.8.0-rc.7", "aws", "C1-smoke")[0])
        booked = round(sum(by[f"v0.8.0-rc.{n}"]["recorded_aws_spend_usd"] for n in range(1, 8)), 2)
        self.assertEqual((booked, round(allocation - booked, 2)), (1.02, 2.98))

    def test_ledger_keeps_estimated_and_billed_apart(self):
        """D-105: the ledger's estimates repeat the booked figures of the release gates; a billed
        amount is only in `billed`."""
        g = json.loads((ROOT / "release-gates.json").read_text())
        ledger = json.loads((ROOT / "cost/campaign-ledger.json").read_text())
        booked = {c["version"]: c["recorded_aws_spend_usd"] for c in g["candidates"] if c["status"] in ("retired", "consumed")}
        self.assertEqual({e["candidate"]: e["estimated_usd"] for e in ledger["estimated"]}, booked)
        self.assertTrue(all("billed_gross_usd" not in e for e in ledger["estimated"]))
        covered = [v for b in ledger["billed"] for v in b["covers"]]
        self.assertEqual(len(covered), len(set(covered)), "a candidate is billed in one group only")
        for b in ledger["billed"]:  # a bill below the booked figure releases nothing: the booked one stays
            self.assertLessEqual(b["billed_gross_usd"], round(sum(booked[v] for v in b["covers"]), 2), b["id"])

    def test_repository_rc8_retired_without_a_tag_and_refused_everywhere(self):
        """D-124, D-125: rc.8 was retired before any tag, publication or execution. Every way in refuses
        it, also with the records an attacker or a mistake could add: an approval row, a tag, a commit."""
        g = json.loads((ROOT / "release-gates.json").read_text())
        rc8 = next(c for c in g["candidates"] if c["version"] == "v0.8.0-rc.8")
        self.assertEqual((rc8["status"], rc8["commit"], rc8["recorded_aws_spend_usd"]), ("retired", None, 0))
        self.assertFalse(C.approval_row((ROOT / "docs/05-approvals.md").read_text(), "v0.8.0-rc.8"))
        for target in ("C1-smoke", "C2-benchmark"):
            ok, msg = preflight.gate_condition(g, "v0.8.0-rc.8", "aws", target)
            self.assertFalse(ok)
            self.assertIn("retired", msg)
        self.assertFalse(C.admission(g, "v0.8.0-rc.8", "C1-smoke")[0])
        self.assertEqual(C.FORWARD["retired"], {"retired"})
        x8 = "d4efbfed37ab443639313e5402805e25d7c2a6e1"
        forged = copy.deepcopy(g)
        next(c for c in forged["candidates"] if c["version"] == "v0.8.0-rc.8")["commit"] = x8
        row = "| D-999 | Candidate v0.8.0-rc.8 for C1-smoke | Approved by the owner, 2026-12-30 |\n"
        for campaign in ("C1-smoke", None):  # a campaign and the publication
            with mock.patch.object(gate, "file_at", return_value="{}"):
                r = C.check("v0.8.0-rc.8", x8, campaign, gates=forged, approvals=row, tags={"v0.7.0", "v0.8.0-rc.8"},
                            tag_of=lambda _t: x8)
            self.assertFalse(r["ok"])
            self.assertIn("authorized", [x["condition"] for x in r["results"] if not x["ok"]])


class CumulativeCapTest(unittest.TestCase):
    def test_a_new_candidate_cannot_reset_the_campaign_allocation(self):
        g = copy.deepcopy(GATES)
        first = next(c for c in g["candidates"] if c["version"] == "v0.8.0-rc.1")
        first["recorded_aws_spend_usd"] = 1.08
        second = {**first, "version": "v0.8.0-rc.2", "status": "authorized", "recorded_aws_spend_usd": 0,
                  "max_authorized_aws_spend_usd": 3}
        g["candidates"].append(second)
        problems = C.spend_problems(second, MODEL, g)
        self.assertTrue(problems and "cumulative" in problems[0], problems)
        second["max_authorized_aws_spend_usd"] = 1.92
        self.assertEqual(C.spend_problems(second, MODEL, g), [])
        self.assertFalse(C.admission(g | {"candidates": g["candidates"][:-1] + [{**second, "max_authorized_aws_spend_usd": 2}]},
                                     "v0.8.0-rc.2", "C1-smoke", MODEL)[0])
        # another campaign's spend does not count against C1
        first["campaigns"] = ["C2-benchmark"]
        second["max_authorized_aws_spend_usd"] = 3
        self.assertEqual(C.spend_problems(second, MODEL, g), [])


class AdmissionTest(unittest.TestCase):
    def test_authorized_candidate_admitted_for_its_campaign_only(self):
        self.assertTrue(C.admission(GATES, "v0.8.0-rc.1", "C1-smoke", MODEL)[0])
        ok, msg = C.admission(GATES, "v0.8.0-rc.1", "C2-benchmark", MODEL)
        self.assertFalse(ok)
        self.assertIn("not a campaign", msg)

    def test_refusals(self):
        cases = {
            "proposed": {"status": "proposed"}, "consumed": {"status": "consumed"}, "retired": {"status": "retired"},
            "no cloud": {"cloud_deployment_permitted": False}, "cap over allocation": {"max_authorized_aws_spend_usd": 3.5},
            "no cap": {"max_authorized_aws_spend_usd": None}, "spent over cap": {"recorded_aws_spend_usd": 3.1},
            "not experimental": {"kind": "release"}, "wrong release": {"release": "v0.9.0"},
        }
        for name, change in cases.items():
            with self.subTest(name):
                self.assertFalse(C.admission(gates_with(**change), "v0.8.0-rc.1", "C1-smoke", MODEL)[0])

    def test_defined_twice_or_badly_named(self):
        g = copy.deepcopy(GATES)
        g["candidates"].append(copy.deepcopy(CAND))
        self.assertFalse(C.admission(g, "v0.8.0-rc.1", "C1-smoke", MODEL)[0])
        for v in ("v0.8.0", "v0.8.0-rc.0", "v0.8.0-rc1", "0.8.0-rc.1"):
            self.assertFalse(C.admission(GATES, v, "C1-smoke", MODEL)[0], v)

    def test_preflight_routes_candidates_and_keeps_releases(self):
        self.assertTrue(preflight.gate_condition(gates_with(), "v0.8.0-rc.1", "aws", "C1-smoke")[0])
        self.assertFalse(preflight.gate_condition(gates_with(), "v0.8.0-rc.1", "aws")[0])
        self.assertFalse(preflight.gate_condition(GATES, "v0.8.0", "aws", "C1-smoke")[0])  # still blocked


class FullCheckTest(unittest.TestCase):
    def test_all_conditions_hold(self):
        out = run()
        self.assertTrue(out["ok"], failed(out))

    def test_each_condition_refuses_on_its_own(self):
        self.assertIn("authorized", failed(run(approvals="")))
        self.assertIn("commit pinned", failed(run(commit="d" * 40)))
        self.assertIn("commit pinned", failed(run(tag="e" * 40)))  # the tag moved: not the pinned commit
        self.assertIn("commit pinned", failed(run(gates=gates_with(commit=None))))
        self.assertIn("campaign listed", failed(run(campaign="C2-benchmark")))
        self.assertIn("test ci-green", failed(run(gh=FakeGitHub("failure"))))
        self.assertIn("required tests", failed(run(gates=gates_with(required_tests=[]))))
        g = copy.deepcopy(GATES)
        g["releases"][1]["status"] = "released"
        self.assertIn("release not yet released", failed(run(gates=g)))

    def test_images_are_tied_to_the_candidate_and_its_commit(self):
        rec = digest_records.record("v0.8.0-rc.1", PIN)
        self.assertTrue(run(images=rec)["ok"])
        for change in ({"commit": "d" * 40}, {"release": "v0.8.0-rc.2"}, {"release": "v0.8.0"}):
            bad = dict(copy.deepcopy(rec), **change)
            self.assertIn("image digests", failed(run(images=bad)), change)

    def test_the_provenance_is_asked_again_of_the_verifier(self):
        """0.8-110: a consistent record that the verifier refuses is refused, and a refused record is not asked about."""
        rec, asked = digest_records.record("v0.8.0-rc.1", PIN), []
        self.assertIn("image provenance", failed(run(images=rec, verify=lambda doc: ["provenance: no attestation"])))
        rec["images"]["pipeline"]["architecture"] = "arm64"
        out = failed(run(images=rec, verify=lambda doc: asked.append(doc) or []))
        self.assertEqual((set(out), asked), ({"image digests", "image provenance"}, []))

    def test_a_verifier_never_run_on_a_real_publication_admits_nothing(self):
        """D-126: neither a campaign nor the next publication."""
        for campaign in ("C1-smoke", None):
            self.assertEqual(list(failed(run(campaign=campaign, pending="pending"))), ["provenance verifier validated on a real publication"])
        self.assertTrue(attestation.not_validated())  # the repository's record, today

    def test_a_disabled_input_refuses_the_campaign_not_the_publication(self):
        """D-125: the Synthea JAR may not run in operation while it is not approved in security."""
        real = (ROOT / C.CAMPAIGN_INPUTS).read_text()
        for name, lock in {"the repository's inputs": real, "unreadable": "{", "missing": None}.items():
            with self.subTest(name), mock.patch(f"{__name__}.INPUTS", lock):
                self.assertIn("operational artifacts", failed(run()))
                self.assertTrue(run(campaign=None)["ok"])
        self.assertIn("synthea", C.disabled_inputs(real)[0])


class WorkflowTest(unittest.TestCase):
    def test_publish_and_campaign_route_candidates_to_their_check(self):
        pub = (ROOT / "infra/github/templates/publish.yml").read_text()
        self.assertIn("(-rc\\.[1-9][0-9]*)?$", pub)
        # ADR 0011: authorization read on HEAD, code from the tag, build from the tag's commit
        self.assertIn('tools/release/candidate.py "$RELEASE" --publish --from-tag --head "$GITHUB_SHA"', pub)
        self.assertIn('git checkout --quiet --detach "$code"', pub)
        self.assertIn('"commit": os.environ["CODE_COMMIT"]', pub)
        camp = (ROOT / "infra/github/templates/campaign.yml").read_text()
        self.assertIn('tools/release/candidate.py "$RELEASE" --campaign "$CAMPAIGN" --from-tag --head "$GITHUB_SHA"', camp)
        self.assertIn("--images images/digests.json --json out/preflight/identity.json", camp)
        self.assertIn('python tools/release/gate.py "$RELEASE"', camp)

    def test_release_workflow_never_releases_a_candidate(self):
        rel = (ROOT / ".github/workflows/release.yml").read_text()
        self.assertIn("never a release", rel)
        steps = rel.split("\njobs:", 1)[1]
        self.assertNotIn("gh release", steps)
        self.assertNotIn("contents: write", rel)


if __name__ == "__main__":
    unittest.main()
