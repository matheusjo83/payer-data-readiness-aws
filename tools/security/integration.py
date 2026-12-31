#!/usr/bin/env python3
"""May this change be merged into main? The differential security check (D-126, 0.8-115).

    integration.py merge --base DIR --head DIR --kev FILE --out DIR --number N --head-sha SHA     a pull request
    integration.py state --head DIR --kev FILE --out DIR                                          main itself
    integration.py known --head DIR --out DIR SCAN...       an artifact scan against the reviewed baseline (evidence for a review)

    integration.py propose --head DIR --decision D-NNN --out DIR REPORT...    write a baseline from reports kept in the repository
                                                                     (a proposal: only the owner's review makes it count)

It never says that something is secure. It answers one question, whether a pull request makes the known situation worse,
and it authorizes no candidate, tag, publication, deployment or campaign: these ask `gate.operational()`, which does not
read this result. No vulnerability is excepted here: D-124 stays as it is.

A blocking finding (scan.py decides what blocks) is tolerated for the merge only when all of this holds:
- it is in tools/security/baseline.json: vulnerability, component, version, artifact, architecture and location, with
  the scan reports that prove it (their SHA-256 is checked, and the finding must be in them);
- main has it today, found by the same scanner, the same database and the same KEV snapshot;
- it is not worse than when it was reviewed, nor worse than in main: score, severity, known exploitation;
- the change does not use the component in more places (imports and names in code, counted file by file).
A vulnerability disclosed later is not in the baseline, so it blocks until it is fixed or until the baseline is reviewed.

The owner's review of exactly this commit is also needed, and never replaces the conditions above, when a change
- adds to the baseline (the review must say "security baseline reviewed");
- touches a security control, or removes a registered security test;
- changes what third-party content an artifact is made of, which the scan of the pinned requirements does not see.

In a pull request the judge is main's copy of this directory (.github/workflows/ci.yml), not the one the change brings.
"""

from __future__ import annotations

import argparse
import ast
import datetime as dt
import hashlib
import json
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if __package__ in (None, ""):
    sys.path.insert(0, str(ROOT))
from tools.security import exceptions as X
from tools.security import scan
from tools.security import sources as S

BASELINE, SCHEMA = "tools/security/baseline.json", "pdr-integration-baseline/1"
KEY = ("vulnerability", "component", "version", "artifact", "architecture", "location")
PHRASE = "security baseline reviewed"
NOTICE = ("This result only compares a change with main. It is not a security approval: no candidate, tag, publication, "
          "deployment or campaign may rest on it.")
CONTROLS = re.compile(r"tools/security/|tools/release/|\.github/|infra/github/|tools/upstream/|"
                      r"tools/checks/(security_integrity|check_repo)\.py$|images/digests\.json$|tools/ci/|" + (OWN_TESTS := r"tests/test_security_(scan|integration)\.py$"))
REGISTERS = "tools/checks/required/"
CONTENT = re.compile(r"(^|/)(Dockerfile[^/]*|[^/]*(requirements|constraints)[^/]*\.txt|\.terraform\.lock\.hcl|[^/]*inputs\.lock\.json)$|"
                     r"^images/[^/]+\.sh$|^upstream\.lock$|^patches/|^tools/lambda/|\.(whl|jar|so|zip|tar|t?gz|exe|dll|duckdb_extension)$")
CODE = re.compile(r"\.(py|sh|ya?ml|sql|toml|tf|hcl|cfg|ini|patch)$|(^|/)(Dockerfile[^/]*|Makefile)$|^adapters/bin/")
# The control and its two test files name what they look for, and a change to them needs the owner; documents use nothing.
NOT_A_USE = re.compile(r"tools/security/|docs/|" + OWN_TESTS)


class Refused(Exception):
    """The comparison cannot be made: never an acceptance."""


def git(root: Path, *args: str) -> str:
    r = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True)
    if r.returncode:
        raise Refused(f"git {args[0]} failed in {root.name}")
    return r.stdout


# --- Occurrences and the reviewed baseline ----------------------------------------------------------------

def occurrences(summary: dict) -> dict[tuple, dict]:
    """The blocking findings of a report of scan.py, one for each vulnerability in each place."""
    out: dict[tuple, dict] = {}
    for part, p in summary["parts"].items():
        artifact = "deps" if summary["kind"] == "deps" else f"{'image' if summary['kind'] == 'images' else 'artifact'}:{part}"
        for f in p["blocking"]:
            cves = sorted({i for i in f["ids"] if S.CVE.fullmatch(i)}) or [min(f["ids"])]
            places = [f["source"]] if "source" in f else f.get("inside") or f.get("locations") or [f.get("type") or "?"]
            for cve in cves:
                for place in places:
                    o = dict(zip(KEY, (cve, f["package"], f["version"], artifact, summary["architecture"], place), strict=True))
                    o |= {"severity": f["severity"], "cvss": f.get("cvss"), "exploited": bool(f["exploited"])}
                    k = tuple(o[x] for x in KEY)
                    out[k] = o if k not in out or worse(o, out[k]) else out[k]
    return out


def worse(now: dict, before: dict) -> str:
    """How an occurrence is worse than another record of itself; "" when it is not."""
    rank = lambda o: X.ORDER.get(o.get("severity") or "Unknown", 5)
    if now["exploited"] and not before.get("exploited"):
        return "it is now known to be exploited"
    if rank(now) > rank(before):
        return f"severity {before.get('severity')} -> {now['severity']}"
    if now.get("cvss") is not None and before.get("cvss") is not None and now["cvss"] > before["cvss"]:
        return f"score {before['cvss']} -> {now['cvss']}"
    return ""


def load_baseline(root: Path) -> dict[tuple, dict]:
    """The reviewed occurrences. Every one must be in a report that is still the one that was reviewed."""
    try:
        doc = json.loads((root / BASELINE).read_text())
        if doc["schema"] != SCHEMA or not re.fullmatch(r"D-\d+", doc["decision"]):
            raise Refused(f"{BASELINE}: not understood")
        proven: dict[tuple, dict] = {}
        for e in doc["evidence"]:
            data = (root / e["file"]).read_bytes()
            if hashlib.sha256(data).hexdigest() != e["sha256"]:
                raise Refused(f"evidence {e['file']} is not the one that was reviewed")
            for k, o in occurrences(json.loads(data)).items():
                proven[k] = o if k not in proven or worse(o, proven[k]) else proven[k]
        out = {tuple(o[x] for x in KEY): o for o in doc["occurrences"]}
        if len(out) != len(doc["occurrences"]):
            raise Refused(f"{BASELINE}: an occurrence is listed twice")
        for k, o in out.items():
            if not all(isinstance(v, str) and v for v in k) or k not in proven:
                raise Refused(f"{BASELINE}: {' '.join(k[:3])} is in none of its reports")
            if worse(o, proven[k]):
                raise Refused(f"{BASELINE}: {' '.join(k[:3])} is recorded worse than in its reports")
        return out
    except FileNotFoundError as exc:
        raise Refused(f"missing: {Path(str(exc.filename)).name}") from exc
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        raise Refused(f"{BASELINE}: not understood ({type(exc).__name__})") from exc


# --- What a change does -----------------------------------------------------------------------------------

def names_of(components: set[str]) -> dict[str, re.Pattern]:
    return {c: re.compile(rf"(?<![\w]){re.escape(c).replace('-', '[-_.]')}(?![\w])", re.IGNORECASE) for c in components}


def uses_in(path: str, text: str, names: dict[str, re.Pattern]) -> dict[str, int]:
    """How often a file uses each component. Python: imports and texts that are the name (an engine, a dynamic import);
    everything else: lines that name it, without comments. Python that cannot be parsed is read as lines."""
    words: list[str] = []
    if path.endswith(".py"):
        try:
            tree = ast.parse(text)
        except (SyntaxError, ValueError):
            tree = None
        if tree is not None:
            for n in ast.walk(tree):
                if isinstance(n, ast.Import):
                    words += [a.name.split(".")[0] for a in n.names]
                elif isinstance(n, ast.ImportFrom):
                    words.append((n.module or "").split(".")[0])
                elif isinstance(n, ast.Constant) and isinstance(n.value, str) and len(n.value) < 5000:
                    # a whole name, or code and SQL in a text: a sentence that only mentions it is not a use
                    words += [w for w in names if re.fullmatch(rf"{re.escape(w)}([.\[=<>~!].*)?", n.value.strip(), re.IGNORECASE)
                              or re.search(rf"\b(import|from)\s+{re.escape(w)}\b|\bcompression\W+{re.escape(w)}\b", n.value, re.IGNORECASE)]
            return {c: n for c, p in names.items() if (n := sum(1 for w in words if p.fullmatch(w)))}
    lines = [x for x in text.splitlines() if not x.lstrip().startswith(("#", "--", "//"))]
    return {c: n for c, p in names.items() if (n := sum(1 for x in lines if p.search(x)))}


def uses(root: Path, components: set[str]) -> dict[tuple[str, str], int]:
    names, out = names_of(components), {}
    for path in git(root, "ls-files", "-z").split("\0"):
        if not path or NOT_A_USE.match(path) or not (CODE.search(path) or scan.DEPENDENCY_FILE.search(path)):
            continue
        file = root / path
        if file.is_symlink() or not file.is_file():
            continue
        for c, n in uses_in(path, file.read_text(errors="replace"), names).items():
            out[(c, path)] = n
    return out


def expanded(before: dict, after: dict) -> list[str]:
    return [f"{c} is used more in {path}: {before.get((c, path), 0)} -> {n}" for (c, path), n in sorted(after.items())
            if n > before.get((c, path), 0)]


def registered(root: Path) -> set[tuple[str, str, str]]:
    return {(f.name, kind, name) for f in (root / REGISTERS).glob("*.json")
            for kind, names in json.loads(f.read_text())["required"].items() for name in names}


def to_review(base: Path, head: Path, changed: list[str], added_to_baseline: list) -> list[str]:
    out = [f"the baseline tolerates {len(added_to_baseline)} more occurrence(s) or tolerates worse ones"] if added_to_baseline else []
    controls = [p for p in changed if CONTROLS.match(p)]
    if controls:
        out.append(f"security controls changed ({len(controls)}): {', '.join(controls[:12])}{' ...' if len(controls) > 12 else ''}")
    gone = registered(base) - registered(head)
    if gone:
        out.append(f"{len(gone)} registered security test(s) removed: {', '.join(sorted(n for _, _, n in gone)[:6])}")
    content = [p for p in changed if CONTENT.search(p) and p not in controls]
    if content:
        out.append(f"third-party content of an artifact changed; only the images workflow examines it: {', '.join(content[:12])}")
    return out


def approved(reviews: list[dict], owner: str, sha: str, phrase: bool) -> str:
    """"" when the owner's last word is an approval of exactly this commit; otherwise what is missing."""
    mine = sorted((r for r in reviews if owner and r.get("login") == owner and r.get("state") in ("APPROVED", "CHANGES_REQUESTED", "DISMISSED")),
                  key=lambda r: str(r.get("submitted_at")))
    if not mine or mine[-1]["state"] != "APPROVED":
        return "no approving review by the owner"
    if mine[-1].get("commit_id") != sha:
        return "the owner approved another commit"
    if phrase and PHRASE not in str(mine[-1].get("body")).lower():
        return f'the owner\'s review does not say "{PHRASE}"'
    return ""


def fetch_reviews(repository: str, number: int) -> list[dict]:
    r = subprocess.run(["gh", "api", "--paginate", f"repos/{repository}/pulls/{number}/reviews", "--jq",
                        ".[] | {login: .user.login, state, commit_id, submitted_at, body} | tojson"], capture_output=True, text=True, timeout=60)
    if r.returncode:
        raise Refused("the reviews could not be read")
    return [json.loads(x) for x in r.stdout.splitlines() if x]


# --- The decision -----------------------------------------------------------------------------------------

def compare(base: dict, head: dict, baseline: dict) -> list[str]:
    """Why the head's blocking findings are not all tolerated. `base` and `head` are reports of scan.py."""
    out = []
    for name, s in (("main", base), ("the change", head)):
        if s.get("error") or not s.get("parts"):
            out.append(f"{name} was not scanned: {s.get('error') or 'an empty report'}")
        for p in (s.get("parts") or {}).values():
            out += [f"{name}: incomplete inventory: {x}" for x in p["failures"]]
            out += [f"{name}: an exception does not count: {x['package']}" for x in p["invalid_exceptions"]]
    asked = [{k: s.get("asked_with", {}).get(k) for k in ("scanner", "kev")} for s in (base, head)]
    if not all(all(a.values()) for a in asked) or asked[0] != asked[1]:
        out.append("main and the change were not judged with the same identified scanner, database and KEV snapshot")
    if out:
        return out
    before = occurrences(base)
    for k, o in sorted(occurrences(head).items()):
        what = f"{o['vulnerability']} in {o['component']} {o['version']} ({o['location']})"
        if k not in before:
            out.append(f"NEW {what}: main does not have it")
        elif k not in baseline:
            out.append(f"NOT REVIEWED {what}: main has it, the baseline does not; fix it, or have the baseline reviewed")
        elif why := worse(o, baseline[k]) or worse(o, before[k]):
            out.append(f"WORSE {what}: {why}")
    return out


def added(before: dict, after: dict) -> list[tuple]:
    return [k for k, o in after.items() if k not in before or worse(o, before[k])]


def pinned_upstream(root: Path) -> None:
    want = json.loads((root / "upstream.lock").read_text())["pinned"]["commit"]
    up = root / ".upstream"
    if not (up / ".git").exists() or git(up, "rev-parse", "HEAD").strip() != want or git(up, "status", "--porcelain").strip():
        raise Refused(f"{root.name}: .upstream is not a clean checkout of the pinned commit")


def scan_trees(roots: dict[str, Path], kev_file: Path, out: Path, now: dt.datetime, criteria: Path) -> dict[str, dict]:
    """One run of the scanner over every tree, so the database cannot differ; then one report for each. The exceptions
    are the same for all of them, those of `criteria`: the change's, and a change to them needs the owner's review."""
    kev, waivers, files = S.load_kev(kev_file, now), X.load(criteria / "tools/security/waivers.json"), {n: scan.dependency_files(r) for n, r in roots.items()}
    raw, identity = scan.osv_scan([f for fs in files.values() for f in fs], out / "osv", now)
    reports = {}
    for name, root in roots.items():
        parts, asked = scan.deps_parts(raw, files[name], root, kev, now, waivers), {"scanner": identity, "kev": kev.record}
        reports[name] = {"kind": "deps", "architecture": "any", "asked_with": asked, "error": None,
                         "ok": all(p["ok"] for p in parts.values()), "parts": parts}
        (out / f"scan-deps-{name}.json").write_text(json.dumps(reports[name], indent=1) + "\n")
    (out / "osv-raw.json").write_text(json.dumps(raw, indent=1))
    return reports


def report(development: str, reasons: list[str], reviews: list[str], head: dict | None, baseline: dict) -> dict:
    found = occurrences(head) if head and head.get("parts") else {}
    return {"schema": "pdr-integration/1", "development_merge": development,
            "operational_security": "BLOCKED" if found or baseline or reasons else "NOT EVALUATED HERE",
            "known_baseline_findings": {"state": "PRESENT" if baseline else "NONE RECORDED", "occurrences": len(baseline)},
            "authorizes_operation": False, "rejected_because": reasons, "needs_review": reviews,
            "findings_in_requirements": list(found.values()),
            "no_longer_in_requirements": [" ".join(k) for k in sorted(baseline) if k[3] == "deps" and head and k not in found]}


def text(r: dict) -> str:
    known = r["known_baseline_findings"]
    lines = ["# Security: may this be merged into main?", "",
             f"**DEVELOPMENT MERGE: {r['development_merge']}**  ", f"**OPERATIONAL SECURITY: {r['operational_security']}**  ",
             f"**KNOWN BASELINE FINDINGS: {known['state']} ({known['occurrences']} occurrences)**", "",
             NOTICE, ""]
    lines += [f"- REJECTED: {x}" for x in r["rejected_because"]] + [f"- OWNER'S REVIEW: {x}" for x in r["needs_review"]]
    lines += [f"- still blocks operation: {o['vulnerability']} in {o['component']} {o['version']} ({o['location']}; {o['severity']}"
              f"{', KNOWN TO BE EXPLOITED' if o['exploited'] else ''})" for o in r["findings_in_requirements"]]
    lines += [f"- no longer found; remove it from the baseline: {x}" for x in r["no_longer_in_requirements"]]
    return "\n".join(lines) + "\n"


def merge(base: Path, head: Path, kev: Path, out: Path, sha: str, owner: str, reviews, now: dt.datetime) -> dict:
    """`reviews` is called only when a review is needed."""
    for root in (base, head):
        pinned_upstream(root)
    known = load_baseline(head)
    had = load_baseline(base) if (base / BASELINE).exists() else {}
    scans = scan_trees({"base": base, "head": head}, kev, out, now, head)
    reasons = compare(scans["base"], scans["head"], known)
    # Of a library inside an image (curl, zlib) the name in code says nothing, unless it is known to be exploited.
    components = {k[1] for k, o in {**had, **known}.items() if k[3] == "deps" or o["exploited"]}
    reasons += expanded(uses(base, components), uses(head, components))
    changed = [p for p in git(head, "diff", "--name-only", "--no-renames", "-z", git(base, "rev-parse", "HEAD").strip(), "HEAD").split("\0") if p]
    more = added(had, known)
    asks = to_review(base, head, changed, more)
    missing = approved(reviews(), owner, sha, bool(more)) if asks else ""
    if missing:
        asks.append(f"missing: {missing} ({sha[:12]})")
    state = "REJECTED" if reasons else "REVIEW REQUIRED" if missing else "ACCEPTED"
    return report(state, reasons, asks, scans["head"], known)


def state(head: Path, kev: Path, out: Path, now: dt.datetime) -> dict:
    pinned_upstream(head)
    known = load_baseline(head)
    s = scan_trees({"head": head}, kev, out, now, head)["head"]
    reasons = compare(s, s, known)
    return report("REJECTED" if reasons else "NOT APPLICABLE (the state of main)", reasons, [], s, known)


def propose(head: Path, reports: list[Path], decision: str) -> dict:
    found: dict[tuple, dict] = {}
    for path in reports:
        for k, o in occurrences(json.loads(path.read_text())).items():
            found[k] = o if k not in found or worse(o, found[k]) else found[k]
    doc = {"schema": SCHEMA, "about": "Blocking findings main already has, tolerated only to merge changes that do not make them worse (D-126). "
           "Not exceptions: every one of them still blocks operation. A change needs the owner's review of the exact commit.",
           "decision": decision, "recorded_on": dt.datetime.now(dt.UTC).date().isoformat(),
           "evidence": [{"file": p.resolve().relative_to(head).as_posix(), "sha256": hashlib.sha256(p.read_bytes()).hexdigest()} for p in reports],
           "occurrences": [found[k] for k in sorted(found)]}
    (head / BASELINE).write_text(json.dumps(doc, indent=1) + "\n")
    return load_baseline(head)


def known_artifacts(head: Path, scans: list[Path]) -> dict:
    """Evidence for a review of changed artifacts: what the scans found that the baseline does not have."""
    baseline, reasons, n = load_baseline(head), [], 0
    for path in scans:
        s = json.loads(path.read_text())
        if s.get("error") or not s.get("parts"):
            reasons.append(f"{path.name}: not a usable scan: {s.get('error')}")
            continue
        for k, o in sorted(occurrences(s).items()):
            n += 1
            if k not in baseline:
                reasons.append(f"NOT IN THE BASELINE {' '.join(k)}")
            elif why := worse(o, baseline[k]):
                reasons.append(f"WORSE {' '.join(k)}: {why}")
    if not scans:
        reasons.append("no scan was given")
    r = report("REJECTED" if reasons else "NOT APPLICABLE (artifacts of this commit)", reasons, [], None, baseline)
    return {**r, "artifact_occurrences": n}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("what", choices=["merge", "state", "known", "propose"])
    ap.add_argument("scans", nargs="*", type=Path)
    ap.add_argument("--base", type=Path)
    ap.add_argument("--head", type=Path, required=True)
    ap.add_argument("--kev", type=Path)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--number", type=int)
    ap.add_argument("--head-sha", default="")
    ap.add_argument("--decision", default="")
    a = ap.parse_intermixed_args(argv)  # as in scan.py
    a.out.mkdir(parents=True, exist_ok=True)
    now, head = dt.datetime.now(dt.UTC), a.head.resolve()
    try:
        if a.what == "merge":
            if not a.base or not a.number or not re.fullmatch(r"[0-9a-f]{40}", a.head_sha):
                raise Refused("merge needs --base, --number and --head-sha")
            r = merge(a.base.resolve(), head, a.kev, a.out, a.head_sha, os.environ.get("GITHUB_REPOSITORY_OWNER", ""),
                      lambda: fetch_reviews(os.environ["GITHUB_REPOSITORY"], a.number), now)
        elif a.what == "state":
            r = state(head, a.kev, a.out, now)
        elif a.what == "known":
            r = known_artifacts(head, a.scans)
        else:
            r = report("NOT APPLICABLE (a proposed baseline)", [], [], None, propose(head, a.scans, a.decision))
    except (Refused, S.Untrusted, OSError, ValueError, KeyError, TypeError, AttributeError, subprocess.SubprocessError) as exc:
        r = report("REJECTED", [f"no comparison: {type(exc).__name__}: {exc}"], [], None, {})
    (a.out / f"integration-{a.what}.json").write_text(json.dumps(r, indent=1) + "\n")
    (a.out / f"integration-{a.what}.md").write_text(text(r))
    print(text(r))
    return 0 if r["development_merge"].startswith(("ACCEPTED", "NOT APPLICABLE")) else 1


if __name__ == "__main__":
    sys.exit(main())
