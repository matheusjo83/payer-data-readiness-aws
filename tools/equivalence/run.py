#!/usr/bin/env python3
"""One side of the 1x equivalence run (0.3-09, design §4): upstream CI's sequence of steps.

    reference   `make <target>` in an unmodified upstream copy (Docker Compose, superuser roles)
    adapted     `adapters/bin/pdr-step <target>` against the patched build copy: non-superuser
                roles, lakehouse on the S3 emulator, services reached through the docker shim.
                The targets that start services (up, fhir-up, dashboard-up) are the platform's
                job on AWS; here they are Compose with tools/equivalence/compose.adapted.yml (the
                local stand-in for the API task definition), run by this driver.

Every step runs even after a failure, so the report shows all outcomes; the exit code is 1 if
any step failed. Writes OUT/steps.json (step, exit code, seconds) and, after `synthea`, the
dataset fingerprint (snapshot.py), so the comparison can first check both runs had the same data.

    python tools/equivalence/run.py reference --upstream .build/reference --out .build/eq/reference
"""

from __future__ import annotations

import argparse
import json
import os
import shlex
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

# Upstream .github/workflows/ci.yml, in its order (v3.7.0 adds fhir-failure-check, item 9.4, after
# the other API checks: it stops and starts the legacy database and takes the Provider Access FHIR
# server off the network and back; D-64). v3.8.0 adds traceability after fhir-validate-all (item
# 10.5) and v3.9.0 rebuilds gold after cdc-check and checks the incremental publish and HAPI's
# persistence across a restart (dbt, fhir-publish-check; item 11.2; A-62, D-68). A step run twice
# is compared per run ("dbt", then "dbt#2"). v3.10.0 (Phase 12, D-110) runs the offline fixtures of the
# reference contract first, audits what each HAPI serves after the initial publish and again after the
# incremental one, and checks the contract against the HL7 packages after fhir-validate-all.
REFERENCE_FIXTURES = ["fhir-reference-test", "fhir-reference-audit-test", "fhir-reference-regression-test",
                      "fhir-reference-history-test"]
SEQUENCE = [
    *REFERENCE_FIXTURES, "up", "fhir-up", "seed", "pbm", "synthea", "ingest", "slot-drill", "dbt", "conformance",
    "fhir-publish", "fhir-reference-audit", "fhir-api-check", "fhir-provider-api-check", "fhir-security-check",
    "fhir-prior-auth-check", "fhir-failure-check", "fhir-validate-all", "fhir-reference-profiles", "traceability",
    "cdc-check", "dbt", "fhir-publish-check", "fhir-reference-audit", "dq-snapshot", "dq-history", "dashboard-up", "dq-check",
]
# Match the CDC inputs before the unseeded PAS scenarios write into the legacy
# source. Validate profiles derived from Gold here. The ordinary CI suite
# runs the API checks that create the Payer-to-Payer and PAS message samples.
MATCHED_SEQUENCE = [
    *SEQUENCE[:SEQUENCE.index("fhir-api-check")],
    "cdc-check", "dbt", "fhir-publish-check", "fhir-reference-audit",
    "fhir-validate-carin", "fhir-validate-pdex", "fhir-validate-provider", "fhir-reference-profiles",
]
# Upstream's report directory of each audit, by the order it runs in (its ci.yml).
AUDIT_DIRS = ("data/fhir_reference_audit/initial", "data/fhir_reference_audit/incremental")
# Upstream v3.5.0 .github/workflows/scale.yml (one factor): the benchmark creates its databases.
SCALE_SEQUENCE = ["synthea", "scale", "dq-history", "dashboard-up", "scale-check"]
# The Compose commands of the service targets (upstream Makefile), with the adapted override.
SERVICE_TARGETS = {
    # The databases are infrastructure (bootstrap.sh, as RDS); upstream's `make up` command goes
    # through the docker shim, which waits for them and applies upstream's init SQL as the role.
    "up": ["up", "-d", "--build", "--wait", "legacy-db", "lakehouse-catalog"],
    "fhir-up": ["--profile", "api", "up", "-d", "--build", "--force-recreate", "fhir-server",
                "fhir-server-provider", "fhir-auth", "fhir-gateway-patient", "fhir-gateway", "fhir-gateway-expiry"],
    "dashboard-up": ["--profile", "dashboard", "up", "-d", "--build", "--wait", "quality-dashboard"],
}


FHIR_UP_DIRS = ("data/fhir_auth/endpoints", "data/fhir_auth/gateway")


def command(mode: str, step: str, upstream: Path, occurrence: int = 1) -> list[str]:
    extra = [f"SCALE={os.environ.get('SCALE', '1')}"] if step == "scale" else []
    if step == "fhir-reference-audit":
        extra = [f"FHIR_AUDIT_DIR={AUDIT_DIRS[occurrence - 1]}"]
    if mode == "reference":
        return ["make", step, *extra]
    if step in SERVICE_TARGETS:
        args = SERVICE_TARGETS[step]
        if step == "up":
            return [str(ROOT / "adapters" / "bin" / "docker"), "compose", *args]
        files = ["-f", "docker-compose.yml", "-f", str(ROOT / "tools" / "equivalence" / "compose.adapted.yml")]
        if step == "fhir-up":
            # As upstream's fhir-up (v3.9.0: mkdir -p data/fhir_auth/endpoints data/fhir_auth/gateway):
            # a bind-mount source Docker creates itself is root's, and fhir-clients could not write it.
            for d in FHIR_UP_DIRS:
                (upstream / d).mkdir(parents=True, exist_ok=True)
            if os.environ.get("PDR_FHIR_OUTAGE_CONTROL", "").startswith("proxy:"):
                # Test profile (A-52, D-66): the Provider Access gateway reaches HAPI through the proxy.
                files += ["-f", str(ROOT / "tools" / "equivalence" / "compose.outage-proxy.yml")]
                args = [*args, "fhir-outage-proxy"]
        return ["docker", "compose", *files, *args]
    return [str(ROOT / "adapters" / "bin" / "pdr-step"), step, *extra]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("mode", choices=["reference", "adapted"])
    ap.add_argument("--upstream", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--suite", choices=["ci", "ci-matched", "scale"], default="ci",
                    help="ci: upstream CI; ci-matched: CDC and FHIR publication; scale: upstream scale benchmark")
    ap.add_argument("--steps", nargs="*")
    ap.add_argument("--around", action="append", default=[], metavar="STEP=COMMAND",
                    help="run COMMAND before (argument 'before') and after ('after') STEP, from the upstream "
                         "copy's directory; not a step: recorded in OUT/hooks.json, a failure fails the run")
    ap.add_argument("--method", type=int, choices=[1, 2], default=1, help="version of the experimental method (method.json)")
    ap.add_argument("--shared-synthea", type=Path, help="method 2: the Synthea files every side uses (shared_inputs.py pack)")
    ap.add_argument("--change-seed", type=int, help="method 2, suite ci: the seed of the changes, one per run")
    args = ap.parse_args(argv)
    if args.method == 2 and (not args.shared_synthea or (args.suite == "ci" and args.change_seed is None)):
        ap.error("method 2 needs --shared-synthea, and --change-seed in the ci suite")
    if args.method == 1 and (args.shared_synthea or args.change_seed is not None):
        ap.error("--shared-synthea and --change-seed belong to method 2")
    steps = args.steps or {"ci": SEQUENCE, "ci-matched": MATCHED_SEQUENCE, "scale": SCALE_SEQUENCE}[args.suite]
    upstream, out = args.upstream.resolve(), args.out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    cdc_evidence, change_evidence = out / "matched-cdc.json", out / "seeded-changes.json"
    seeded = args.method == 2 and args.suite == "ci"
    if seeded:
        change_evidence.unlink(missing_ok=True)
    if args.suite == "ci-matched":
        cdc_evidence.unlink(missing_ok=True)
    results, hooks = [], []
    runs: dict[str, int] = {}
    around = {}
    for spec in args.around:
        step, _, cmd = spec.partition("=")
        if not cmd:
            ap.error(f"--around {spec!r}: expected STEP=COMMAND")
        around[step] = shlex.split(cmd)

    def hook(step: str, phase: str) -> None:
        if step in around:
            rc = subprocess.run([*around[step], phase], cwd=upstream).returncode
            hooks.append({"step": step, "phase": phase, "exit": rc})
            (out / "hooks.json").write_text(json.dumps(hooks, indent=2) + "\n")

    for step in steps:
        runs[step] = runs.get(step, 0) + 1
        cmd = command(args.mode, step, upstream, runs[step])
        env = None
        if step == "cdc-check" and (args.suite == "ci-matched" or seeded):
            wrapper = Path(__file__).with_name("cdc_replay.py").resolve()
            env = {**os.environ, "EQ_CDC_PYTHON": sys.executable, "EQ_CDC_EVIDENCE": str(cdc_evidence)}
            if seeded:
                env |= {"EQ_CHANGE_SEED": str(args.change_seed), "EQ_CHANGE_EVIDENCE": str(change_evidence)}
            if args.mode == "reference":
                cmd.append(f"PY={wrapper}")
            else:
                env["PDR_PYTHON"] = str(wrapper)
        hook(step, "before")
        print(f"::group::{step}", flush=True)
        started = time.monotonic()
        code = subprocess.run(cmd, cwd=upstream, env=env).returncode
        results.append({"step": step, "exit": code, "seconds": round(time.monotonic() - started, 1)})
        print(f"::endgroup::\n{step}: exit {code}", flush=True)
        hook(step, "after")
        if step == "scale" and code == 0:
            # D-48: the same initial dataset and the same applied change batch on every side.
            rc = subprocess.run([sys.executable, str(ROOT / "tools" / "equivalence" / "snapshot.py"), "after-scale",
                                 "--upstream", str(upstream), "--out", str(out)]).returncode
            results.append({"step": "exact-data", "exit": rc, "seconds": 0.0})
        if step == "synthea" and code == 0 and args.method == 2:
            # M1: this side's own generation is checked and recorded, then every side reads the same files.
            rc = subprocess.run([sys.executable, str(ROOT / "tools" / "equivalence" / "shared_inputs.py"), "apply",
                                 "--upstream", str(upstream), "--shared", str(args.shared_synthea.resolve()), "--out", str(out)]).returncode
            results.append({"step": "shared-synthea", "exit": rc, "seconds": 0.0})
        if step == "synthea":
            # In the scale suite no legacy database exists yet (the benchmark creates it).
            subprocess.run([sys.executable, str(ROOT / "tools" / "equivalence" / "snapshot.py"), "fingerprint",
                            "--upstream", str(upstream), "--out", str(out),
                            *(["--files-only"] if args.suite == "scale" else [])], check=False)
        (out / "steps.json").write_text(json.dumps({"mode": args.mode, "suite": args.suite, "method": args.method, "steps": results}, indent=2) + "\n")
    failed = [r["step"] for r in results if r["exit"] != 0]
    failed_hooks = [f"{h['step']} ({h['phase']})" for h in hooks if h["exit"] != 0]
    print("failed steps:", failed or "none")
    if around:
        print("failed hooks:", failed_hooks or "none")
    return 1 if failed or failed_hooks or (args.suite == "ci-matched" and not cdc_evidence.is_file()) else 0


if __name__ == "__main__":
    sys.exit(main())
