#!/usr/bin/env python3
"""Proof of the Provider Access outage through the test profile's proxy (A-52, D-66).

Run around upstream's `fhir-failure-check` on the adapted side of the equivalence (run.py
--around), from the upstream copy's directory, with the environment bootstrap.sh sets:

    drill.py before --out DIR     HAPI's identity (container id, start time, restart count) and its
                                  resource counts, read through the proxy while it is open
    drill.py after  --out DIR     1. the failure check went through the proxy: at least one cut and
                                     one open, none of the proxy's upstream connections opened
                                     while cut, and upstream's "FHIR server down" checks all passed
                                  2. HAPI neither restarted nor republished during it: the same
                                     identity and the same counts as before
                                  3. the explicit cut: a connection already open through the proxy
                                     (a request answered on it) is closed by the cut; a request on a
                                     new connection gets no answer (refused, or closed by Docker's
                                     port publisher locally) and none reaches HAPI (the proxy's
                                     upstream connection count does not move); after `open` a new
                                     request is answered
                                  4. HAPI again unchanged after that

It shows the application's and the proxy's behaviour, not a network failure on AWS. Writes
DIR/outage_<phase>.json; exits 1 if any condition fails or any evidence is missing.
"""

from __future__ import annotations

import argparse
import datetime as dt
import http.client
import json
import os
import socket
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "adapters"))

from pdr_adapters import outage_proxy

# upstream docker-compose.yml container_name; another name only for a local test of the drill itself
HAPI = os.environ.get("PDR_OUTAGE_HAPI_CONTAINER", "payer-fhir-server-provider")
TYPES = ("Patient", "Coverage", "ExplanationOfBenefit", "Consent", "Group", "Practitioner", "Organization")


def env(name: str) -> str:
    value = os.environ.get(name, "")
    if not value:
        raise SystemExit(f"{name} is not set (tools/equivalence/bootstrap.sh)")
    return value


def control_path() -> str:
    kind, _, path = env("PDR_FHIR_OUTAGE_CONTROL").partition(":")
    if kind != "proxy" or not path:
        raise SystemExit("PDR_FHIR_OUTAGE_CONTROL: expected proxy:<socket>")
    return path


def proxy_addr() -> tuple[str, int]:
    return "127.0.0.1", int(env("PDR_OUTAGE_PORT"))


def docker_bin() -> str:
    return os.environ.get("PDR_DOCKER_REAL", "docker")


def hapi_identity() -> dict:
    out = subprocess.run([docker_bin(), "inspect", "--format",
                          "{{json .Id}} {{json .State.StartedAt}} {{json .RestartCount}} {{json .State.Running}}", HAPI],
                         capture_output=True, text=True)
    if out.returncode:
        return {"error": out.stderr.strip()}
    cid, started, restarts, running = (json.loads(x) for x in out.stdout.split())
    return {"id": cid, "started_at": started, "restart_count": restarts, "running": running}


def request(conn: http.client.HTTPConnection, path: str) -> tuple[int, bytes]:
    conn.request("GET", path, headers={"Accept": "application/fhir+json", "Cache-Control": "no-cache"})
    r = conn.getresponse()
    return r.status, r.read()


def hapi_counts() -> dict:
    conn = http.client.HTTPConnection(*proxy_addr(), timeout=60)
    counts = {}
    try:
        for t in TYPES:
            status, body = request(conn, f"/fhir/{t}?_summary=count")
            counts[t] = json.loads(body).get("total") if status == 200 else f"HTTP {status}"
    finally:
        conn.close()
    return counts


def state() -> dict:
    return {"at": dt.datetime.now(dt.UTC).isoformat(timespec="seconds"), "hapi": hapi_identity(),
            "counts": hapi_counts(), "proxy": outage_proxy.command(control_path(), "status")}


def new_request() -> str:
    """A new connection and a request on it while cut. On the task's loopback the kernel refuses it;
    through Docker's published port (the local test profile) the port publisher accepts the
    handshake, finds nothing listening behind it and closes. Either way no answer may come back;
    whether the request reached HAPI is read from the proxy's own count."""
    try:
        s = socket.create_connection(proxy_addr(), timeout=5)
    except ConnectionRefusedError:
        return "refused"
    except OSError as exc:
        return f"error: {exc}"
    with s:
        try:
            s.sendall(b"GET /fhir/metadata HTTP/1.1\r\nHost: drill\r\nConnection: close\r\n\r\n")
            return "closed without an answer" if s.recv(1) == b"" else "answered"
        except (ConnectionResetError, BrokenPipeError):
            return "closed without an answer"
        except TimeoutError:
            return "no answer (timeout)"


NOT_ANSWERED = {"refused", "closed without an answer"}


def explicit_cut() -> dict:
    """Open a connection and use it, cut, check it closed and a new one refused, open, use a new one."""
    path, out = control_path(), {}
    conn = http.client.HTTPConnection(*proxy_addr(), timeout=30)
    out["before_cut_status"] = request(conn, "/fhir/metadata?_summary=true")[0]
    before = outage_proxy.command(path, "status")
    cut = outage_proxy.command(path, "cut")
    out["cut"] = {"state": cut["state"], "closed": cut["closed"]}
    try:
        conn.sock.settimeout(5)
        try:
            out["open_connection_after_cut"] = "closed" if conn.sock.recv(1) == b"" else "data"
        except (ConnectionResetError, BrokenPipeError):
            out["open_connection_after_cut"] = "closed"
        except TimeoutError:
            out["open_connection_after_cut"] = "still open"
        new = [new_request() for _ in range(3)]
        out["new_connections_while_cut"] = new
        during = outage_proxy.command(path, "status")
        out["upstream_connections_during_cut"] = during["upstream_connections"] - before["upstream_connections"]
        out["upstream_connections_while_cut"] = during["upstream_connections_while_cut"]
    finally:
        conn.close()
        opened = outage_proxy.command(path, "open")
    out["open"] = opened["state"]
    fresh = http.client.HTTPConnection(*proxy_addr(), timeout=30)
    try:
        out["after_open_status"] = request(fresh, "/fhir/metadata?_summary=true")[0]
    finally:
        fresh.close()
    out["passed"] = (out["before_cut_status"] == 200 and cut["state"] == "cut" and cut["closed"] >= 1
                     and out["open_connection_after_cut"] == "closed" and set(new) <= NOT_ANSWERED
                     and out["upstream_connections_during_cut"] == 0 and out["upstream_connections_while_cut"] == 0
                     and out["open"] == "open" and out["after_open_status"] == 200)
    return out


def unchanged(a: dict, b: dict) -> dict:
    ha, hb = a["hapi"], b["hapi"]
    same_server = (bool(ha.get("id")) and ha.get("id") == hb.get("id") and ha.get("started_at") == hb.get("started_at")
                   and ha.get("restart_count") == hb.get("restart_count") == 0 and hb.get("running") is True)
    counts_ok = all(isinstance(v, int) for v in a["counts"].values()) and a["counts"] == b["counts"] \
        and sum(a["counts"].values()) > 0
    return {"not_restarted": same_server, "not_republished": counts_ok, "passed": same_server and counts_ok}


def failure_report() -> dict:
    p = Path("data/fhir_failure.json")
    if not p.is_file():
        return {"passed": False, "detail": "data/fhir_failure.json missing"}
    groups = json.loads(p.read_text()).get("groups", {})
    g = groups.get("FHIR server down")
    return {"passed": bool(g) and g["passed"] == g["total"] and g["total"] > 0, "group": g}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("phase", choices=["before", "after"])
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args(argv)
    args.out.mkdir(parents=True, exist_ok=True)
    if args.phase == "before":
        doc = state()
        (args.out / "outage_before.json").write_text(json.dumps(doc, indent=2) + "\n")
        ok = doc["proxy"]["state"] == "open" and doc["hapi"].get("running") is True
        print(json.dumps(doc))
        return 0 if ok else 1
    before_file = args.out / "outage_before.json"
    if not before_file.is_file():
        print("missing evidence: outage_before.json", file=sys.stderr)
        return 1
    before = json.loads(before_file.read_text())
    after_check = state()
    p0, p1 = before["proxy"], after_check["proxy"]
    through_proxy = {"cuts": p1["cuts"] - p0["cuts"], "opens": p1["opens"] - p0["opens"], "state": p1["state"],
                     "upstream_connections_while_cut": p1["upstream_connections_while_cut"]}
    through_proxy["passed"] = (through_proxy["cuts"] >= 1 and through_proxy["opens"] >= 1
                               and through_proxy["state"] == "open" and through_proxy["upstream_connections_while_cut"] == 0)
    time.sleep(1)
    drill = explicit_cut()
    after_drill = state()
    doc = {"before": before, "after_failure_check": after_check, "after_drill": after_drill,
           "conditions": {
               "1 failure check through the proxy": through_proxy,
               "1 upstream's FHIR server down checks": failure_report(),
               "2 HAPI unchanged across the failure check": unchanged(before, after_check),
               "3 explicit cut": drill,
               "4 HAPI unchanged across the explicit cut": unchanged(after_check, after_drill)}}
    doc["passed"] = all(c["passed"] for c in doc["conditions"].values())
    (args.out / "outage_after.json").write_text(json.dumps(doc, indent=2) + "\n")
    for name, c in doc["conditions"].items():
        print(f"{'PASS' if c['passed'] else 'FAIL'}  {name}")
    return 0 if doc["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
