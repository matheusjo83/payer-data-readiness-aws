#!/usr/bin/env python3
"""Break-glass wrapper (D-80): one manual destructive command, run by the owner under the
deployment's lease, with an authorization record, a timeout and an audit record. Offline design
(document 24); no AWS call happens in its tests.

    python tools/lifecycle/breakglass.py --deployment-id ID --authorization FILE \\
        --timeout SECONDS --state-bucket BUCKET --out DIR -- COMMAND [ARGS...]

What it enforces, in order:
  1. the authorization record: schema, ID, deployment, validity window (at most 24 h), maximum
     runtime, the command (one of its allowed argument prefixes) and the operator;
  2. the caller's identity: the operator named in the record; never a campaign role
     (pdr-github-*) or the watchdog's;
  3. the lease: acquired with a conditional write as holder `breakglass`, whose `max_runtime_s`
     is the wrapper's timeout plus the interruption margin. A valid lease of any other holder
     refuses the run (no concurrency with a campaign, the cleanup or the watchdog); an expired
     one is taken over only on the runtime proof (A-72), never on expiry alone;
  4. an intent write immediately before the command starts, with at least MIN_REMAINING_S left;
  5. while the command runs: the heartbeat, and a suspend watcher. The lease's clock is
     CLOCK_BOOTTIME where the platform has it (it counts time spent suspended); on a resume the
     lease is renewed at once, and a lost lease interrupts the command;
  6. interruption on lease loss, timeout or SIGINT/SIGTERM: SIGINT, SIGTERM after GRACE_S,
     SIGKILL after KILL_AFTER_S. On Linux the command also dies with the wrapper (PDEATHSIG, set
     by a launcher that then execs the command);
  7. the release with the outcome, and the audit record (no account ID, no ARN).

What it cannot enforce: IAM does not require the lease, so an operator with break-glass
credentials can always bypass this wrapper. It is a discipline and an audit trail, not a control
(document 24, section 5).
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import re
import sys
import threading
import time
from collections.abc import Callable
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "lifecycle"))
sys.path.insert(0, str(ROOT / "tools" / "lifecycle"))

import supervise as S
from pdr_lifecycle import lease as L

SCHEMA = 1
AUTH_ID = re.compile(r"^BG-\d{8}-\d{2}$")
DEPLOYMENT_ID = re.compile(r"^[a-z0-9][a-z0-9-]{2,62}$")
MAX_WINDOW_S = 24 * 3600
MAX_TIMEOUT_S = 3600
GRACE_S, KILL_AFTER_S = 60, 30
MARGIN_S = GRACE_S + KILL_AFTER_S + 60  # the holder's bound covers the interruption too
LEASE_TTL_S, LEASE_SAFETY_S = 600, 180
HEARTBEAT_S = 60
MIN_REMAINING_S = 300
SUSPEND_THRESHOLD_S = 5.0  # boot-time clock ahead of the monotonic clock by more: a suspension
FORBIDDEN_ROLES = re.compile(r"^(pdr-github-|pdr-watchdog)")
EXIT = {"success": 0, "failure": 1, "refused": 2, "interrupted": 3, "cancelled": 130}


class Refused(Exception):
    pass


def boottime() -> float:
    """Seconds on a clock that keeps counting while the machine is suspended (Linux
    CLOCK_BOOTTIME). Elsewhere the monotonic clock, which may stop during a suspension: the
    suspend watcher's wall-clock check is then the only detection (document 24, section 5)."""
    clk = getattr(time, "CLOCK_BOOTTIME", None)
    return time.clock_gettime(clk) if clk is not None else time.monotonic()


def _parse(t: str) -> dt.datetime:
    v = dt.datetime.fromisoformat(t)
    if v.tzinfo is None:
        raise ValueError("time without a zone")
    return v


# --- 1. the authorization record ------------------------------------------------------------
def load_authorization(path: Path, *, deployment_id: str, command: list[str], timeout_s: int,
                       now: dt.datetime) -> tuple[dict, str]:
    raw = path.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    try:
        rec = json.loads(raw)
    except ValueError as exc:
        raise Refused("the authorization record is not JSON") from exc
    need = {"schema", "id", "approved_by", "operator", "deployment_id", "reason", "not_before", "expires_at",
            "max_runtime_s", "commands"}
    if not isinstance(rec, dict) or need - rec.keys():
        raise Refused(f"the authorization record lacks {sorted(need - set(rec or {}))}")
    if rec["schema"] != SCHEMA or not AUTH_ID.match(str(rec["id"])):
        raise Refused("the authorization record has another schema or an invalid ID (BG-YYYYMMDD-NN)")
    if not str(rec["reason"]).strip() or not str(rec["approved_by"]).strip():
        raise Refused("the authorization record needs a reason and an approver")
    if rec["deployment_id"] != deployment_id or not DEPLOYMENT_ID.match(deployment_id):
        raise Refused("the authorization record names another deployment")
    try:
        nb, exp = _parse(rec["not_before"]), _parse(rec["expires_at"])
    except (TypeError, ValueError) as exc:
        raise Refused("the authorization record's times are invalid (ISO 8601 with a zone)") from exc
    if not nb < exp or (exp - nb).total_seconds() > MAX_WINDOW_S:
        raise Refused(f"the authorization window must be positive and at most {MAX_WINDOW_S // 3600} h")
    if not nb <= now < exp:
        raise Refused("the authorization record is not valid now")
    limit = rec["max_runtime_s"]
    if not isinstance(limit, int) or not 0 < timeout_s <= min(limit, MAX_TIMEOUT_S):
        raise Refused(f"the timeout must be positive and at most the record's max_runtime_s and {MAX_TIMEOUT_S} s")
    prefixes = rec["commands"]
    if not isinstance(prefixes, list) or not prefixes or not all(isinstance(p, list) and p for p in prefixes):
        raise Refused("the authorization record lists no command")
    if not command or not any(command[:len(p)] == p for p in prefixes):
        raise Refused("the command is not one the authorization record allows")
    return rec, digest


# --- 2. the caller ---------------------------------------------------------------------------
def principal_of(identity: dict) -> tuple[str, str]:
    """(principal name, session name) from sts:GetCallerIdentity, never the ARN or the account."""
    arn = identity.get("Arn", "")
    m = re.fullmatch(r"arn:aws:sts::" r"\d{12}:assumed-role/(?:[\w+=,.@-]+/)*([\w+=,.@-]+)/([\w+=,.@-]+)", arn)
    if m:
        return m.group(1), m.group(2)
    m = re.fullmatch(r"arn:aws:iam::" r"\d{12}:user/(?:[\w+=,.@-]+/)*([\w+=,.@-]+)", arn)
    if m:
        return m.group(1), ""
    raise Refused("the caller is neither an assumed role nor an IAM user")


def check_operator(identity: dict, auth: dict) -> tuple[str, str]:
    name, session = principal_of(identity)
    if FORBIDDEN_ROLES.match(name):
        raise Refused("a campaign role or the watchdog's never runs break-glass")
    if name != auth["operator"]:
        raise Refused("the caller is not the operator the authorization record names")
    return name, session


# --- 5. suspension ---------------------------------------------------------------------------
class SuspendWatcher:
    """Compares the boot-time clock (counts suspension) with the monotonic clock (Linux: does not)
    and the wall clock. A jump means the machine was suspended: the lease is renewed at once; if
    that fails, `on_lost` interrupts the command."""

    def __init__(self, lease: L.Lease, on_lost: Callable[[str], None], *, boot: Callable[[], float] = boottime,
                 mono: Callable[[], float] = time.monotonic, wall: Callable[[], float] = time.time,
                 poll_s: float = 1.0, wait: Callable[[float], bool] | None = None):
        self.lease, self.on_lost = lease, on_lost
        self.boot, self.mono, self.wall, self.poll_s = boot, mono, wall, poll_s
        self._stop = threading.Event()
        self._wait = wait or self._stop.wait
        self.suspensions: list[dict] = []
        self._thread = threading.Thread(target=self._run, name="suspend-watcher", daemon=True)

    def check(self, last: tuple[float, float, float]) -> tuple[float, float, float]:
        now = (self.boot(), self.mono(), self.wall())
        gap = max(now[0] - last[0], now[2] - last[2]) - (now[1] - last[1])
        if gap > SUSPEND_THRESHOLD_S:
            event = {"gap_s": round(gap, 1)}
            try:
                self.lease.renew()
                event["lease"] = "renewed after resume"
            except L.LeaseError as exc:
                event["lease"] = f"lost after resume: {exc}"
                self.on_lost(f"suspended for {gap:.0f} s; {exc}")
            self.suspensions.append(event)
        return now

    def _run(self):
        last = (self.boot(), self.mono(), self.wall())
        while not self._stop.is_set():
            if self._wait(self.poll_s) and self._stop.is_set():
                return
            last = self.check(last)

    def __enter__(self):
        self._thread.start()
        return self

    def __exit__(self, *exc):
        self._stop.set()
        self._thread.join(timeout=10)
        return False


# Linux: the command receives SIGTERM if the wrapper dies (even by SIGKILL), so the lease's runtime
# bound also bounds the command. Set in a fresh interpreter that then execs the command (never in
# a preexec_fn, which is unsafe with the heartbeat threads running). If the wrapper is already
# gone when the launcher starts, the command is not started. Elsewhere prctl is absent: the command
# simply runs (document 24, section 5).
LAUNCHER = """
import ctypes, os, signal, sys
try:
    ctypes.CDLL(None, use_errno=True).prctl(1, signal.SIGTERM)  # PR_SET_PDEATHSIG
except (OSError, AttributeError):
    pass
if os.getppid() != int(sys.argv[1]):
    sys.exit("breakglass: the wrapper is gone; the command was not started")
os.execvp(sys.argv[2], sys.argv[2:])
"""


def launched(command: list[str]) -> list[str]:
    return [sys.executable, "-c", LAUNCHER, str(os.getpid()), *command]


# --- the run ---------------------------------------------------------------------------------
def run(args, *, store: L.Store, identity: dict, clock: Callable[[], dt.datetime] = L.utcnow,
        boot: Callable[[], float] = boottime, mono: Callable[[], float] = time.monotonic,
        wall: Callable[[], float] = time.time, cancel: threading.Event = S.CANCEL,
        heartbeat_s: float = HEARTBEAT_S, grace_s: float = GRACE_S, kill_after_s: float = KILL_AFTER_S,
        watch_poll_s: float = 1.0) -> dict:
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    audit: dict = {"schema": SCHEMA, "tool": "breakglass", "deployment_id": args.deployment_id,
                   "command": args.command, "timeout_s": args.timeout, "started_at": clock().isoformat(),
                   "result": None, "lease": [], "note": "never a clean result: the audit of document 19 decides"}
    try:
        auth, digest = load_authorization(Path(args.authorization), deployment_id=args.deployment_id,
                                          command=args.command, timeout_s=args.timeout, now=clock())
        audit["authorization"] = {"id": auth["id"], "sha256": digest, "approved_by": auth["approved_by"],
                                  "reason": auth["reason"]}
        audit["operator"], audit["session"] = check_operator(identity, auth)
        holder = L.Holder("breakglass", f"{auth['id']}:{audit['session'] or audit['operator']}",
                          args.timeout + MARGIN_S)
        lease = L.Lease(store, args.deployment_id, holder, LEASE_TTL_S, LEASE_SAFETY_S, clock=clock, monotonic=boot)
        try:
            rec = lease.acquire()
        except L.LeaseBusy as exc:
            raise Refused(f"the lease is held: {exc}") from exc
        except L.LeaseError as exc:
            raise Refused(f"the lease cannot be taken: {type(exc).__name__}: {exc}") from exc
        audit["lease"].append(rec["history"][-1]["event"])
        audit["lease_generation"] = rec["generation"]
    except Refused as exc:
        audit.update(result="refused", reason=str(exc))
        return _finish(audit, out, clock)

    lost = threading.Event()

    def on_lost(reason: str):
        audit["lease"].append(f"lost: {reason}")
        lost.set()
    try:
        try:
            lease.intent(f"breakglass {auth['id']}: {' '.join(args.command)[:150]}", min_remaining_s=MIN_REMAINING_S)
        except L.LeaseError as exc:
            audit.update(result="interrupted", reason=f"lease lost before the command started: {exc}")
            return _finish(audit, out, clock)
        deadline = boot() + args.timeout
        with L.Heartbeat(lease, heartbeat_s, on_lost), \
                SuspendWatcher(lease, on_lost, boot=boot, mono=mono, wall=wall, poll_s=watch_poll_s) as watcher:
            res = S.supervise(launched(args.command), log=out / "command.log",
                              deadline=deadline, lost=lost, cancel=cancel, grace_s=grace_s,
                              kill_after_s=kill_after_s, monotonic=boot, poll_s=0.2)
        audit["suspensions"] = watcher.suspensions
        audit.update(exit=res["exit"], interrupted=res["interrupted"], signals=res["signals"],
                     potentially_started=res["potentially_started"])
        if res["interrupted"] == "cancelled":
            audit["result"] = "cancelled"
        elif res["interrupted"]:
            audit.update(result="interrupted", reason=res["interrupted"])
        else:
            audit["result"] = "success" if res["exit"] == 0 else "failure"
    finally:
        if lease.held:
            try:
                lease.release(f"breakglass {auth['id']}: {audit['result'] or 'aborted'} (not audited)")
                audit["lease"].append("released")
            except L.LeaseError as exc:
                audit["lease"].append(f"release failed: {exc}")
        else:
            audit["lease"].append("not released: lost or expired; it expires on its own")
    return _finish(audit, out, clock)


def _finish(audit: dict, out: Path, clock) -> dict:
    audit["ended_at"] = clock().isoformat()
    (out / "breakglass-audit.json").write_text(json.dumps(audit, indent=2, sort_keys=True) + "\n")
    print(json.dumps({k: audit.get(k) for k in ("result", "reason", "exit", "interrupted")}))
    return audit


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--deployment-id", required=True)
    ap.add_argument("--authorization", required=True)
    ap.add_argument("--timeout", type=int, required=True)
    ap.add_argument("--state-bucket", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("command", nargs=argparse.REMAINDER)
    a = ap.parse_args(argv)
    if a.command[:1] == ["--"]:
        a.command = a.command[1:]
    import boto3

    session = boto3.Session()
    S.install_signal_handlers()
    audit = run(a, store=L.S3Store(session.client("s3"), a.state_bucket),
                identity=session.client("sts").get_caller_identity())
    return EXIT[audit["result"]]


if __name__ == "__main__":
    sys.exit(main())
