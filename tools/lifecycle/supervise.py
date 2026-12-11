"""Supervision of Terraform subprocesses (D-80): lease loss, deadline and cancellation.

`supervise()` runs one command (terraform apply or destroy) while a lease heartbeat renews the
campaign's lease. It interrupts the command in a controlled way when:

- the lease is lost or cannot be renewed before its local deadline (`lease lost`);
- the job's internal deadline passes (`deadline`);
- the process receives SIGINT or SIGTERM, as on a GitHub cancellation (`cancelled`).

Interruption is SIGINT first (Terraform stops starting new operations, waits for the ones in
flight and writes its state), SIGTERM after `grace_s`, SIGKILL after a further `kill_after_s`.

From Terraform's progress lines it records which operations started and which completed. An
operation that started but did not complete is **potentially started**: AWS may still be
carrying it out (an asynchronous create or delete), so the caller never treats the deployment as
clean after an interruption. The state file is never touched here; Terraform writes it.
"""

from __future__ import annotations

import re
import signal
import subprocess
import threading
import time
from collections.abc import Callable
from pathlib import Path

STARTED = re.compile(r"^(?P<addr>\S.*?): (?P<verb>Creating|Destroying|Modifying|Still creating|Still destroying)")
DONE = re.compile(r"^(?P<addr>\S.*?): (?P<verb>Creation complete|Destruction complete|Modifications complete)")
ANSI = re.compile(r"\x1b\[[0-9;]*m")

CANCEL = threading.Event()  # set by the signal handler of the controller


def install_signal_handlers() -> None:
    """SIGINT and SIGTERM (a GitHub cancellation sends both, in that order) set CANCEL instead of
    killing the controller, so it can interrupt Terraform and record what happened."""
    def handler(signum, _frame):
        CANCEL.set()
    signal.signal(signal.SIGINT, handler)
    signal.signal(signal.SIGTERM, handler)


class Progress:
    def __init__(self):
        self.started: dict[str, str] = {}
        self.completed: set[str] = set()

    def feed(self, line: str) -> None:
        line = ANSI.sub("", line).strip()
        m = DONE.match(line)
        if m:
            self.completed.add(m.group("addr"))
            return
        m = STARTED.match(line)
        if m and not m.group("verb").startswith("Still"):
            self.started[m.group("addr")] = m.group("verb")

    def potentially_started(self) -> list[dict]:
        return [{"address": a, "operation": v} for a, v in sorted(self.started.items()) if a not in self.completed]


def supervise(cmd: list[str], *, log: Path, deadline: float, lost: threading.Event,
              cancel: threading.Event = CANCEL, grace_s: float = 60, kill_after_s: float = 30,
              monotonic: Callable[[], float] = time.monotonic, poll_s: float = 0.5, env: dict | None = None) -> dict:
    """Run `cmd`, stream its output to `log`, and interrupt it on `lost`, `deadline` or `cancel`."""
    progress = Progress()
    log.parent.mkdir(parents=True, exist_ok=True)
    with log.open("w") as out:
        p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=env,
                             start_new_session=True)  # our own signals go to the controller only

        def pump():
            for line in p.stdout:
                out.write(line)
                out.flush()
                progress.feed(line)
        reader = threading.Thread(target=pump, name="terraform-output", daemon=True)
        reader.start()
        reason, signals = None, []
        while p.poll() is None:
            if reason is None:
                if lost.is_set():
                    reason = "lease lost"
                elif cancel.is_set():
                    reason = "cancelled"
                elif monotonic() >= deadline:
                    reason = "deadline"
                if reason:
                    signals += interrupt(p, grace_s, kill_after_s)
                    break
            time.sleep(poll_s)
        p.wait()
        reader.join(timeout=10)
    return {"command": cmd[1:], "exit": p.returncode, "interrupted": reason, "signals": signals,
            "potentially_started": progress.potentially_started(), "completed": sorted(progress.completed)}


def interrupt(p: subprocess.Popen, grace_s: float, kill_after_s: float) -> list[str]:
    sent = []
    for sig, wait in ((signal.SIGINT, grace_s), (signal.SIGTERM, kill_after_s), (signal.SIGKILL, None)):
        if p.poll() is not None:
            break
        p.send_signal(sig)
        sent.append(sig.name)
        if wait is None:
            break
        try:
            p.wait(wait)
        except subprocess.TimeoutExpired:
            continue
    return sent
