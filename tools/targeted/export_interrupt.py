#!/usr/bin/env python3
"""Targeted test of an interrupted FHIR export (D-111): does a stopped gateway leave files on the FHIR server?

One network path per run (direct, or through this repository's outage proxy). Two parts:

  held      the gateway is stopped exactly at one of three points (hold_gateway.py), REPEATS times each
  natural   the gateway is killed right after the export is accepted, as upstream's check does, NATURAL times;
            where the kill landed is read afterwards

A held scenario counts only if the point was reached, which three sources must agree on: the gateway's own event,
the export jobs the FHIR server stored, and the address in the job store. Otherwise it is INVALID, never clean. An
interruption before the export reached the server is reported as such: nothing was there to clean.
"Clean" and "leftover" describe this run. They do not establish what happened in run 51335162343.

Everything is written as it happens, with sanitized logs. Exit: 0 every scenario valid and clean, 1 files left
over, 2 a scenario invalid or the run stopped early. There is no retry.

    python tools/targeted/export_interrupt.py --path direct --upstream DIR --out DIR   (after the stack is up)
"""

from __future__ import annotations

import argparse
import contextlib
import datetime as dt
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from tools.equivalence.snapshot import Sanitizer, sanitized

BASE = "http://localhost:8092/fhir"
GROUP = "attribution-P0000103"  # the list of upstream's own check
GATEWAY, SERVER, PROXY = "payer-fhir-gateway", "payer-fhir-server-provider", "pdr-fhir-outage-proxy"
JOB_STORED = "Stored new BULK_EXPORT job"
# point -> (export jobs the server must have stored, address recorded in the job store)
EXPECTED = {"before": (0, False), "between": (1, False), "after": (1, True)}
REPEATS, NATURAL = 3, 10
REACH_SECONDS, FINISH_SECONDS = 60, 300
# Upstream discards an interrupted export for up to 120 s; one takes about 20 s. Files that appear late still count.
OBSERVE_MIN, OBSERVE_MAX = 45, 150
CAVEAT = ("This run shows what an interruption at a known point does. It does not establish the cause of the files left "
          "in run 51335162343, whose logs were not kept.")


def now() -> str:
    return dt.datetime.now(dt.UTC).isoformat(timespec="milliseconds")


class Docker:
    """The running containers. Replaced in the tests."""

    def _run(self, *args: str, check: bool = True) -> subprocess.CompletedProcess:
        return subprocess.run(["docker", *args], capture_output=True, text=True, errors="replace", timeout=120, check=check)

    def kill(self) -> None:
        self._run("kill", GATEWAY)

    def start(self) -> None:
        self._run("start", GATEWAY)

    def logs(self, name: str, since: str) -> str:
        p = self._run("logs", "--timestamps", "--since", since, name, check=False)
        return p.stdout + p.stderr if p.returncode == 0 else ""

    def upstream_url(self) -> str:
        env = json.loads(self._run("inspect", "--format", "{{json .Config.Env}}", GATEWAY).stdout)
        return next(e.split("=", 1)[1] for e in env if e.startswith("UPSTREAM_FHIR_URL="))

    def versions(self) -> dict:
        return {n: self._run("inspect", "--format", "{{.Config.Image}} {{.Image}}", n, check=False).stdout.strip()
                for n in (GATEWAY, SERVER, PROXY)}


class Api:
    """The gateway's HTTP interface, with upstream's own SMART clients."""

    def __init__(self, upstream: Path):
        os.chdir(upstream)  # upstream's client reads its keys from data/fhir_auth
        sys.path.insert(0, str(upstream / "fhir"))
        from smart_client import BackendClient
        self.provider = BackendClient(f"provider-{GROUP.removeprefix('attribution-')}",
                                      "system/Patient.rs system/Coverage.rs system/Group.rs")
        self.admin = BackendClient("admin-provider-access", "system/*.cruds")

    def call(self, method: str, url: str, body: dict | None = None, client=None, **headers):
        req = urllib.request.Request(url, method=method, data=json.dumps(body).encode() if body else None, headers={
            "Accept": "application/fhir+json", "Content-Type": "application/fhir+json", "Cache-Control": "no-cache",
            **(client.headers() if client else {}), **headers})
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                status, hdrs, raw = r.status, dict(r.headers), r.read()
        except urllib.error.HTTPError as e:
            status, hdrs, raw = e.code, dict(e.headers), e.read()
        with contextlib.suppress(ValueError):
            return status, hdrs, json.loads(raw) if raw else {}
        return status, hdrs, {}

    def begin(self) -> str:
        body = {"resourceType": "Parameters", "parameter": [{"name": "_type", "valueString": "Patient,Coverage"}]}
        status, headers, _ = self.call("POST", f"{BASE}/Group/{GROUP}/$davinci-data-export", body, self.provider,
                                       Prefer="respond-async")
        if status != 202:
            raise RuntimeError(f"the export was not accepted: HTTP {status}")
        return headers["Content-Location"]

    def poll(self, url: str) -> tuple[int, dict]:
        status, _, doc = self.call("GET", url, client=self.provider, Accept="application/json")
        return status, doc

    def files(self) -> int:
        status, _, doc = self.call("GET", f"{BASE}/Binary?_summary=count", client=self.admin)
        if status != 200 or not isinstance(doc.get("total"), int):
            raise RuntimeError(f"the files on the FHIR server cannot be counted: HTTP {status}")
        return doc["total"]

    def remove_files(self) -> None:
        _, _, doc = self.call("GET", f"{BASE}/Binary?_count=50", client=self.admin)
        for e in doc.get("entry", []):
            self.call("DELETE", f"{BASE}/Binary/{e['resource']['id']}", client=self.admin)

    def up(self) -> bool:
        try:
            return self.call("GET", f"{BASE}/metadata")[0] == 200
        except OSError:
            return False


def job_row(job: str) -> dict:
    import psycopg
    with psycopg.connect(os.environ["LEGACY_PG_DSN"]) as con:
        row = con.execute("SELECT state, attempts, upstream_poll IS NOT NULL FROM bulk_export.job WHERE id = %s", [job]).fetchone()
    return {"state": row[0], "attempts": row[1], "address_recorded": row[2]} if row else {}


class Test:
    def __init__(self, path: str, out: Path, hold: Path, api, docker, row=job_row, clock=time):
        self.path, self.out, self.hold = path, out, hold
        self.api, self.docker, self.row, self.clock = api, docker, row, clock
        self.clean = Sanitizer()
        self.doc = {"schema": "pdr-export-interrupt/1", "class": "local test, no AWS", "path": path, "started_at": now(),
                    "caveat": CAVEAT, "outcome": "not finished", "scenarios": [],
                    "plan": {"held": list(EXPECTED), "repeats": REPEATS, "natural": NATURAL, "observe_seconds": [OBSERVE_MIN, OBSERVE_MAX]}}

    def save(self) -> None:
        self.out.mkdir(parents=True, exist_ok=True)
        (self.out / "result.json").write_text(json.dumps(self.doc, indent=1) + "\n")

    def until(self, ready, seconds: float, pause: float = 0.2):
        end = self.clock.monotonic() + seconds
        while True:
            if value := ready():
                return value
            if self.clock.monotonic() > end:
                return None
            self.clock.sleep(pause)

    def reached(self) -> dict | None:
        with contextlib.suppress(FileNotFoundError):
            for line in (self.hold / "events.jsonl").read_text().splitlines():
                if (e := json.loads(line)).get("event") == "reached":
                    return e
        return None

    def stored(self, since: str) -> int:
        return self.docker.logs(SERVER, since).count(JOB_STORED)

    def scenario(self, point: str, n: int) -> dict:
        r = {"point": point, "n": n, "started_at": now(), "status": "INVALID"}
        self.doc["scenarios"].append(r)
        since = r["started_at"]
        try:
            self.interrupt(r, point, since)
        except Exception as exc:  # noqa: BLE001 - recorded; the scenario stays INVALID and the run goes on
            r["reason"] = f"{type(exc).__name__}: {sanitized(str(exc), self.clean)}"[:400]
        finally:
            r["finished_at"] = now()
            d = self.out / f"{point}-{n}"
            d.mkdir(parents=True, exist_ok=True)
            for name in (GATEWAY, SERVER, *([PROXY] if self.path == "proxy" else [])):
                with contextlib.suppress(OSError, subprocess.SubprocessError):
                    (d / f"{name}.log").write_text(sanitized(self.docker.logs(name, since), self.clean))
            self.save()
            print(json.dumps({k: r.get(k) for k in ("point", "n", "status", "landed", "files_left", "reason")}), flush=True)
        return r

    def interrupt(self, r: dict, point: str, since: str) -> None:
        if left := self.api.files():
            r["reason"] = f"{left} files were on the server before the export started"
            return
        for name in ("events.jsonl", "arm", "taken"):
            (self.hold / name).unlink(missing_ok=True)
        if point != "natural":
            (self.hold / "arm.new").write_text(point)
            (self.hold / "arm.new").rename(self.hold / "arm")
        poll = self.api.begin()
        job = poll.rsplit("/", 1)[1]
        r["accepted_at"] = now()
        if point != "natural":
            r["reached"] = self.until(self.reached, REACH_SECONDS)
        self.docker.kill()
        r["killed_at"] = now()
        self.clock.sleep(2)  # a request already sent is stored by the server even if its sender is gone
        jobs, row = self.stored(since), self.row(job)
        r["server_jobs_at_kill"], r["job_row_at_kill"] = jobs, row
        (self.hold / "arm").unlink(missing_ok=True)
        self.docker.start()
        r["restarted_at"] = now()
        restarted = self.clock.monotonic()
        if not self.until(self.api.up, 120, 1):
            r["reason"] = "the gateway did not come back"
            return
        seen = (min(jobs, 1), bool(row.get("address_recorded")))
        r["landed"] = next((p for p, e in EXPECTED.items() if e == seen), "unknown")
        self.observe(r, poll, job, restarted)
        if r["landed"] == "unknown" or (point != "natural" and (not r["reached"] or r["landed"] != point or jobs > 1)):
            r["reason"] = f"the point was not reached as intended: event {bool(r.get('reached'))}, landed {r['landed']}, jobs {jobs}"
        elif not r["rerun_completed"]:
            r["reason"] = "the interrupted export did not complete after the restart"
        elif r["files_left"]:
            r["status"] = "LEFTOVER"
        else:
            r["status"] = "NOTHING TO CLEAN" if r["landed"] == "before" else "CLEAN"

    def observe(self, r: dict, poll: str, job: str, restarted: float) -> None:
        done = self.until(lambda: (s := self.api.poll(poll))[0] != 202 and s, FINISH_SECONDS, 1)
        row = self.row(job)
        r["rerun"] = {"http": done[0] if done else None, **row}
        r["rerun_completed"] = bool(done) and done[0] == 200 and row.get("state") == "complete" and row.get("attempts", 0) >= 1
        r["finished_after_seconds"] = round(self.clock.monotonic() - restarted, 1)
        series, zeros = [], 0
        while True:
            age, count = round(self.clock.monotonic() - restarted, 1), self.api.files()
            series.append([age, count])
            zeros = zeros + 1 if count == 0 else 0
            if (age >= OBSERVE_MIN and zeros >= 3) or age >= OBSERVE_MAX:
                break
            self.clock.sleep(3)
        r["files_over_time"], r["files_left"] = series, series[-1][1]
        if r["files_left"]:  # recorded first; removed so that the next scenario starts from an empty server
            self.api.remove_files()
            r["files_after_test_removal"] = self.api.files()

    def run(self, repeats: int = REPEATS, natural: int = NATURAL) -> int:
        self.save()
        code = 2
        try:
            url = self.docker.upstream_url()
            self.doc["gateway_upstream"], self.doc["images"] = url, self.docker.versions()
            if (PROXY.removeprefix("pdr-") in url) != (self.path == "proxy"):
                raise RuntimeError(f"the gateway does not use the path under test ({self.path}): {url}")
            if not self.until(self.api.up, 120, 1):
                raise RuntimeError("the gateway is not up")
            for n in range(1, repeats + 1):
                for point in EXPECTED:
                    self.scenario(point, n)
            for n in range(1, natural + 1):
                self.scenario("natural", n)
            status = [r["status"] for r in self.doc["scenarios"]]
            code = 2 if "INVALID" in status or not status else 1 if "LEFTOVER" in status else 0
            self.doc["outcome"] = {0: "every scenario valid, no file left", 1: "files left over", 2: "a scenario is invalid"}[code]
        except BaseException as exc:
            self.doc["outcome"] = f"stopped: {type(exc).__name__}: {sanitized(str(exc), self.clean)}"[:400]
            raise
        finally:
            self.doc["finished_at"] = now()
            self.doc["sanitizer"] = self.clean.report()
            self.save()
            (self.out / "summary.md").write_text(self.markdown())
        return code

    def markdown(self) -> str:
        lines = [f"# Interrupted export, path: {self.path}", "", f"Outcome: **{self.doc['outcome']}**. {CAVEAT}", "",
                 "| Interruption | Landed | Status | Scenarios |", "|---|---|---|---:|"]
        count: dict = {}
        for r in self.doc["scenarios"]:
            key = (r["point"], r.get("landed", "-"), r["status"])
            count[key] = count.get(key, 0) + 1
        return "\n".join([*lines, *(f"| {a} | {b} | {c} | {n} |" for (a, b, c), n in sorted(count.items()))]) + "\n"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--path", choices=("direct", "proxy"), required=True)
    ap.add_argument("--upstream", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--hold", type=Path, default=os.environ.get("PDR_HOLD_HOST_DIR"))
    args = ap.parse_args(argv)
    out, hold = args.out.resolve(), Path(args.hold).resolve()
    return Test(args.path, out, hold, Api(args.upstream.resolve()), Docker()).run()


if __name__ == "__main__":
    sys.exit(main())
