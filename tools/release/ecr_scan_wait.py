#!/usr/bin/env python3
"""Wait for the registry's basic scan of one image digest, bounded (ADR 0014 D3, backlog 0.8-45).

`aws ecr wait image-scan-complete` gives up at the first ScanNotFoundException, which the
registry returns for a few seconds after a push (O-2 run 49128327489: the waiter failed two
seconds after the push). This waits instead, within a deadline (300 s by default), with a backoff
of 5, 10, 20 and then 30 s, and only for the expected transient conditions:

- ScanNotFoundException (the scan of a just-pushed image is not registered yet);
- a scan status of PENDING or IN_PROGRESS;
- ThrottlingException.

Anything else ends the wait at once with a failure: a FAILED, UNSUPPORTED_IMAGE,
FINDINGS_UNAVAILABLE or SCAN_ELIGIBILITY_EXPIRED status, an access error, a missing image or
repository, or any unexpected error. It never pushes, tags or retries a push, and it does not
read the findings' severity: publish.yml checks Critical findings after it, unchanged.

    python3 tools/release/ecr_scan_wait.py --repository pdr-images/pipeline --digest sha256:... [--timeout 300]

Exit 0: scan COMPLETE. Exit 1: definitive failure or deadline. Exit 2: bad arguments. Standard
library only; calls the AWS CLI of the runner.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import time
from collections.abc import Callable

BACKOFF = (5, 10, 20, 30)
TRANSIENT_ERRORS = {"ScanNotFoundException", "ThrottlingException"}
TRANSIENT_STATUS = {"PENDING", "IN_PROGRESS"}
DEFINITIVE_STATUS = {"FAILED", "UNSUPPORTED_IMAGE", "FINDINGS_UNAVAILABLE", "SCAN_ELIGIBILITY_EXPIRED"}
DIGEST = re.compile(r"sha256:[0-9a-f]{64}")
REPOSITORY = re.compile(r"[a-z0-9]+(?:[._-][a-z0-9]+)*(?:/[a-z0-9]+(?:[._-][a-z0-9]+)*)*")
ERROR_CODE = re.compile(r"An error occurred \(([A-Za-z]+)\)")


def describe(repository: str, digest: str) -> tuple[str | None, str | None, str]:
    """(status, error code, message) of one describe-image-scan-findings call."""
    r = subprocess.run(["aws", "ecr", "describe-image-scan-findings", "--repository-name", repository,
                        "--image-id", f"imageDigest={digest}", "--query", "imageScanStatus", "--output", "json"],
                       capture_output=True, text=True)
    if r.returncode == 0:
        try:
            return (json.loads(r.stdout) or {}).get("status"), None, ""
        except json.JSONDecodeError:
            return None, "UnparsableResponse", r.stdout[-300:]
    m = ERROR_CODE.search(r.stderr)
    return None, m.group(1) if m else "UnknownError", r.stderr.strip()[-300:]


def wait(repository: str, digest: str, timeout_s: float = 300,
         call: Callable[[str, str], tuple] = describe, sleep: Callable[[float], None] = time.sleep,
         clock: Callable[[], float] = time.monotonic, log: Callable[[str], None] = print) -> tuple[bool, list[dict]]:
    """(scan complete, attempts). Transient conditions wait; anything else ends at once."""
    start, attempts = clock(), []
    for i in range(10_000):
        status, error, message = call(repository, digest)
        elapsed = clock() - start
        attempts.append({"attempt": i + 1, "elapsed_s": round(elapsed, 1), "status": status, "error": error})
        if status == "COMPLETE":
            log(f"scan COMPLETE after {elapsed:.0f} s ({i + 1} call(s))")
            return True, attempts
        if error and error not in TRANSIENT_ERRORS:
            log(f"definitive error {error}: {message}")
            return False, attempts
        if status in DEFINITIVE_STATUS or (status and status not in TRANSIENT_STATUS):
            log(f"definitive scan status {status}")
            return False, attempts
        pause = BACKOFF[min(i, len(BACKOFF) - 1)]
        if elapsed + pause > timeout_s:
            log(f"deadline: scan not complete within {timeout_s:.0f} s (last: {status or error})")
            return False, attempts
        log(f"waiting {pause} s: {status or error}")
        sleep(pause)
    return False, attempts


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--repository", required=True)
    ap.add_argument("--digest", required=True)
    ap.add_argument("--timeout", type=int, default=300)
    ap.add_argument("--attempts-out", help="write the attempts as JSON (evidence)")
    a = ap.parse_args(argv)
    if not REPOSITORY.fullmatch(a.repository) or not DIGEST.fullmatch(a.digest) or not 30 <= a.timeout <= 900:
        print("bad arguments: repository name, sha256 digest, timeout 30-900 s", file=sys.stderr)
        return 2
    ok, attempts = wait(a.repository, a.digest, a.timeout)
    if a.attempts_out:
        with open(a.attempts_out, "w") as fh:
            json.dump({"repository": a.repository, "digest": a.digest, "complete": ok, "attempts": attempts}, fh, indent=2)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
