#!/usr/bin/env python3
"""Security scan gates (0.4-03, 0.4-04, D-37; 0.8-109, D-124, D-125).

    scan.py deps     --kev FILE --out DIR [REQUIREMENTS...]      OSV-Scanner on the pinned versions (--no-resolve); without
                     names, every dependency file of the repository and of the pinned upstream
    scan.py images   --kev FILE --out DIR --arch ARCH SBOM...    Grype on each image SBOM (pdr-NAME.spdx.json)
    scan.py artifact --kev FILE --out DIR --arch ARCH --name NAME PATH
                     what is inside the files themselves (observe.py): libraries compiled into packages, JARs,
                     DuckDB extensions, a Lambda package, or the whole filesystem of an image (docker export)

Blocking, in every kind:
- a finding known to be exploited (CISA KEV), whatever its severity;
- a finding of Unknown severity, or without a score;
- Critical (images, artifacts) or CVSS >= 7.0 (deps);
- an exception that is incomplete, expired, too long, revoked or for something else (exceptions.py);
- a scan that identified nothing, a scanner that misses a canary, and a database or KEV snapshot that is not
  identified or is older than 24 hours (sources.py): these are failures, not zero findings.
Only for artifacts: a library without a version, machine code nobody explained, and a library for which the scanner's
database has no data. An empty answer about them is no answer.

Every finding is kept in the report (scan-*.json and a Markdown summary), with what the scan was asked with.
High findings do not block an image: they are counted, and reviewed one by one before a candidate.

Why --no-resolve: OSV-Scanner's own resolution of unpinned transitive dependencies reported versions that are not
installed (measured 2026-12-08: pillow 9.5.0 and pyarrow 9.0.0 where the images hold 11.3.0 and 25.0.1). What is
installed is scanned through the image SBOMs instead.
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if __package__ in (None, ""):
    sys.path.insert(0, str(ROOT))
from tools.security import exceptions as X
from tools.security import observe as O
from tools.security import sources as S

WAIVERS = X.WAIVERS
EMBEDDED = ROOT / "tools/security/embedded.json"
DEPS_BLOCKING_CVSS = 7.0


DEPENDENCY_FILE = re.compile(r"(^|/)[^/]*(requirements|constraints)[^/]*\.txt$")
OTHER_MANIFEST = re.compile(r"(^|/)(package(-lock)?\.json|yarn\.lock|pnpm-lock\.yaml|go\.(mod|sum)|Cargo\.(toml|lock)|pom\.xml|[^/]+\.gradle(\.kts)?|"
                            r"Pipfile(\.lock)?|poetry\.lock|uv\.lock|pyproject\.toml|setup\.(py|cfg)|Gemfile(\.lock)?|environment\.ya?ml)$")
UPSTREAM_FILES = (".upstream/requirements.txt", ".upstream/dashboard/requirements.txt")
OSV_DATABASE = "https://osv-vulnerabilities.storage.googleapis.com/PyPI/all.zip"
OSV_CANARY = ("pyyaml==5.3\n", "CVE-2020-1747")


def dependency_files(root: Path) -> list[Path]:
    """Every file with pinned Python packages, found here and not listed by the workflow: a list could leave one out."""
    r = subprocess.run(["git", "-C", str(root), "ls-files", "-z"], capture_output=True, text=True)
    tracked = [p for p in r.stdout.split("\0") if p]
    if r.returncode or not tracked:
        raise S.Untrusted("the repository's files could not be listed")
    if other := [p for p in tracked if OTHER_MANIFEST.search(p)]:
        raise S.Untrusted(f"dependencies in a form this gate does not read: {', '.join(other[:5])}")
    files = [root / p for p in (*sorted(p for p in tracked if DEPENDENCY_FILE.search(p)), *UPSTREAM_FILES)]
    if missing := [f.name for f in files if f.is_symlink() or not f.is_file()]:
        raise S.Untrusted(f"dependency files missing: {', '.join(missing)}")
    return files


def osv_scan(files: list[Path], work: Path, now: dt.datetime) -> tuple[dict, dict]:
    """One run over all the files, with one downloaded database that is identified by its bytes, and a canary."""
    database = work / "db"
    if database.exists():
        raise S.Untrusted("the scanner's database is not a fresh download")
    canary = work / "canary/requirements.txt"
    canary.parent.mkdir(parents=True)
    canary.write_text(OSV_CANARY[0])
    cmd = ["osv-scanner", "scan", "source", "--config", NO_CONFIG, "--no-resolve", "--all-packages", "--offline-vulnerabilities", "--download-offline-databases",
           "--format", "json"]
    for f in (canary, *files):
        cmd += ["-L", f"requirements.txt:{f.resolve()}"]
    raw = run(cmd, {**os.environ, "OSV_SCANNER_LOCAL_DB_CACHE_DIRECTORY": str(database.resolve())})
    if not any(OSV_CANARY[1] in f["ids"] for f in osv_findings(raw) if f["package"] == "pyyaml" and f["version"] == "5.3"):
        raise S.Untrusted("nothing found in the canary: the scanner or its database does not work")
    raw["results"] = [r for r in raw["results"] if Path(r["source"]["path"]).resolve() != canary.resolve()]
    identity = osv_database(database, now)
    shutil.rmtree(work)  # identified by its hash; 40 MB of it are not evidence
    return raw, identity


def osv_database(folder: Path, now: dt.datetime) -> dict:
    found = sorted(folder.rglob("all.zip"))
    if [f.parent.name for f in found] != ["PyPI"]:
        raise S.Untrusted("the scanner's database was not found, or is not the one of PyPI alone")
    try:
        with zipfile.ZipFile(found[0]) as z:
            newest, n = max(json.loads(z.read(i))["modified"] for i in z.infolist()), len(z.infolist())
    except (OSError, ValueError, KeyError, zipfile.BadZipFile) as exc:
        raise S.Untrusted(f"the scanner's database was not read ({type(exc).__name__})") from exc
    S.fresh("the newest entry of the scanner's database", newest, now)
    version = subprocess.run(["osv-scanner", "--version"], capture_output=True, text=True).stdout.splitlines()
    with found[0].open("rb") as f:
        checksum = f"sha256:{hashlib.file_digest(f, 'sha256').hexdigest()}"
    return {"scanner": "osv-scanner", "scanner_version": version[0].split()[-1] if version else "", "source": OSV_DATABASE,
            "entries": n, "newest_entry": newest, "checksum": checksum}


def deps_parts(raw: dict, files: list[Path], root: Path, kev: S.Kev, now: dt.datetime, waivers: list[dict]) -> dict:
    mine = {f.resolve() for f in files}
    raw = {"results": [r for r in raw["results"] if Path(r["source"]["path"]).resolve() in mine]}
    findings = osv_findings(raw, root)
    res = judge(findings, "deps", deps_blocking, waivers, now, kev, failures=osv_unread(raw, files))
    return {"pinned requirements": {**res, "files": [f.relative_to(root).as_posix() if f.is_relative_to(root) else f.name for f in files],
                                    "counts": severity_counts(findings), "findings": findings}}


def osv_findings(report: dict, root: Path = ROOT) -> list[dict]:
    out = []
    for result in report.get("results", []):
        source = Path(result["source"]["path"])
        source = source.relative_to(root).as_posix() if source.is_relative_to(root) else source.name
        for p in result.get("packages", []):
            for g in p.get("groups", []):
                score = g.get("max_severity") or ""
                cvss = float(score) if score else None
                out.append({"source": source, "package": p["package"]["name"], "version": p["package"]["version"],
                            "ids": sorted({*g["ids"], *g.get("aliases", [])}), "cvss": cvss,
                            "severity": "Unknown" if cvss is None else "Critical" if cvss >= 9 else "High" if cvss >= 7
                            else "Medium" if cvss >= 4 else "Low"})
    return out


def osv_unread(report: dict, paths: list[Path]) -> list[str]:
    """Requirement files of which the scanner did not list every pinned line."""
    seen = {Path(r["source"]["path"]).resolve(): {(canonical(p["package"]["name"]), p["package"]["version"]) for p in r.get("packages", [])}
            for r in report.get("results", [])}
    out = []
    for path in paths:
        want = {(canonical(n), v) for n, v in re.findall(r"^\s*([A-Za-z0-9][\w.-]*)(?:\[[^\]]*\])?==([^\s;\\#]+)", path.read_text(), re.MULTILINE)}
        missing = want - seen.get(path.resolve(), set())
        if not want or missing:
            out.append(f"{path.name}: {'no pinned version' if not want else f'{len(missing)} of {len(want)} pins not identified by the scanner'}")
    return out


def canonical(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def grype_findings(report: dict) -> list[dict]:
    out = []
    for m in report.get("matches", []):
        v, a = m["vulnerability"], m["artifact"]
        ids = {v["id"], *(r["id"] for r in m.get("relatedVulnerabilities") or [])}
        out.append({"package": a["name"], "version": a["version"], "type": a.get("type"),
                    "locations": sorted({x["path"] for x in a.get("locations") or [] if x.get("path")}), "ids": sorted(ids),
                    "severity": v.get("severity") or "Unknown", "fix": v.get("fix", {}).get("versions") or [],
                    "fix_state": v.get("fix", {}).get("state"),
                    "scanner_kev": sorted(k["cve"] for k in v.get("knownExploited") or [] if k.get("cve"))})
    return out


def judge(findings: list[dict], scope: str, blocking, waivers: list[dict], now: dt.datetime, kev: S.Kev,
          architecture: str = "any", op: dict | None = None, failures: list[str] = ()) -> dict:
    """`failures`: why the scan itself cannot be trusted or is not complete; any of them fails it."""
    op, today = op or X.operational(), now.date()
    bad = [{"scope": w.get("scope"), "package": w.get("package"), "version": w.get("version"), "problems": p}
           for w in waivers if (p := X.problems(w, today, op))]
    good = [w for w in waivers if not X.problems(w, today, op)]
    blocked, accepted, used = [], [], []
    for f in findings:
        f = {**f, "exploited": sorted({*kev.hits(f["ids"]), *f.get("scanner_kev", [])})}
        if not (f["exploited"] or blocking(f)):
            continue
        why = "no exception"
        for w in good:
            if X.matching(w, scope, architecture, f):
                why = X.releases(w, f)
                if not why:
                    accepted.append({**f, "scope": scope, "waiver_expires": w["expires"], "classification": w["classification"]})
                    used.append(w)
                    break
        if why:
            blocked.append({**f, "scope": scope, "why": why})
    stale = [w for w in waivers if w.get("scope") == scope and w not in used]
    return {"blocking": blocked, "waived": accepted, "invalid_exceptions": bad, "unused_waivers_in_scope": stale,
            "failures": list(failures), "ok": not (blocked or bad or failures)}


def deps_blocking(f: dict) -> bool:
    return f["cvss"] is None or f["cvss"] >= DEPS_BLOCKING_CVSS


def image_blocking(f: dict) -> bool:
    return f["severity"] not in ("Negligible", "Low", "Medium", "High")  # Critical, Unknown and any word not known here


def severity_counts(findings: list[dict], key: str = "severity") -> dict:
    counts: dict[str, int] = {}
    for f in findings:
        k = str(f.get(key))
        counts[k] = counts.get(k, 0) + 1
    return dict(sorted(counts.items()))


def sbom_packages(doc: dict) -> int:
    """Packages with a name, a version and an identifier the scanner can use."""
    if "packages" in doc:
        return sum(1 for p in doc["packages"] if p.get("name") and p.get("versionInfo")
                   and any(r.get("referenceType") in ("purl", "cpe23Type") for r in p.get("externalRefs") or []))
    return sum(1 for c in doc.get("components") or [] if c.get("name") and c.get("version") and (c.get("purl") or c.get("cpe")))


# --- What is inside an artifact ------------------------------------------------------------------------

def resolve(observation: dict, register: dict) -> tuple[list[dict], list[str]]:
    """Components with a version, and what is still not known about the rest."""
    known = {(c["file_sha256"], c["name"]): c for c in register.get("components", [])}
    sha = {f["path"]: f["sha256"] for f in observation["files"]}
    found: dict[tuple, dict] = {}
    unknown: dict[str, set] = {}
    for n in observation["names"]:
        top = n["where"].split("!", 1)[0]
        file, version = sha.get(top, observation["subject_sha256"]), n["version"]
        if version is None:
            entry = known.get((file, n["name"]))
            if not entry or not all(entry.get(k) for k in ("version", "evidence", "identified_by", "confidence")):
                unknown.setdefault(n["name"], set()).add(n["owner"] or top)
                continue
            version = entry["version"]
        c = found.setdefault((n["purl"], version), {"name": n["name"], "version": version, "purl": n["purl"],
                                                     "files": set(), "owners": set()})
        c["files"].add(file)
        c["owners"].add(n["owner"] or top)
    gaps = [f"{name}: compiled in, version not known ({', '.join(sorted(w))})" for name, w in sorted(unknown.items())]
    return [{**c, "files": sorted(c["files"]), "owners": sorted(c["owners"])} for _, c in sorted(found.items())], gaps


def cyclonedx(name: str, components: list[dict]) -> dict:
    out = []
    for i, c in enumerate(components):
        cpe = O.MARKS.get(c["name"], {}).get("cpe") if c["purl"].startswith("pkg:generic/") else None
        item = {"bom-ref": f"c{i}", "type": "library", "name": c["name"], "version": c["version"], "purl": f"{c['purl']}@{c['version']}"}
        if c["purl"].startswith("pkg:maven/"):
            item["group"] = c["purl"].split("/")[1]
        if cpe:
            item["cpe"] = f"cpe:2.3:a:{cpe}:{c['version']}:*:*:*:*:*:*:*"
        out.append(item)
    return {"bomFormat": "CycloneDX", "specVersion": "1.6", "version": 1,
            "metadata": {"component": {"type": "library", "name": name}}, "components": out}


def without_data(components: list[dict], database: Path) -> list[str]:
    """Libraries looked up by product for which the database has no product: its silence says nothing of them."""
    out = []
    db = sqlite3.connect(f"file:{database}?mode=ro&immutable=1", uri=True)
    try:
        for name in sorted({c["name"] for c in components if c["purl"].startswith("pkg:generic/")}):
            product = O.MARKS.get(name, {}).get("cpe", ":").split(":")
            if not db.execute("SELECT 1 FROM cpes JOIN affected_cpe_handles a ON a.cpe_id = cpes.id WHERE vendor = ? AND product = ? LIMIT 1",
                              product).fetchone():
                out.append(f"{name}: the scanner's database has nothing about it; another source has to be asked")
    except sqlite3.Error as exc:
        raise S.Untrusted(f"the database's products were not read ({type(exc).__name__})") from exc
    finally:
        db.close()
    return out


def coverage(observation: dict, gaps: list[str], register: dict) -> dict:
    """What the scan answers for, and what it does not."""
    explained = {e["file_sha256"] for e in register.get("explained", []) if e.get("by") and e.get("evidence")}
    silent = [f for f in observation["files"] if not f["named"] and f["sha256"] not in explained]
    by: dict[str, int] = {}
    for f in silent:
        key = f"{f['kind']} in {f['owner'] or 'no package'}"
        by[key] = by.get(key, 0) + 1
    if silent:
        gaps = [*gaps, f"{len(silent)} files in which nothing was recognized, not explained: " +
                ", ".join(f"{k} ({n})" for k, n in sorted(by.items(), key=lambda x: -x[1])[:12])]
    if not observation["names"]:
        gaps = [*gaps, "nothing was identified in the artifact"]
    return {"files_read": observation["files_read"], "files_to_explain": len(observation["files"]),
            "files_unexplained": len(silent), "java_classes": observation["java_classes"], "gaps": gaps}


# --- Running the scanners ------------------------------------------------------------------------------

NO_CONFIG = "an empty configuration"

def run(cmd: list[str], env: dict | None = None) -> dict:
    """Run a scanner in an empty folder. Both read a configuration, which can ignore findings, from the folder they run in
    or from the one of the scanned file: a change could bring one. Their caller names an empty configuration instead."""
    with tempfile.TemporaryDirectory() as empty:
        config = Path(empty) / "none.yaml"  # Grype refuses a name without a known extension
        config.touch()
        r = subprocess.run([str(config) if c is NO_CONFIG else c for c in cmd], capture_output=True, text=True, env=env, cwd=empty)
    if r.returncode not in (0, 1):  # both scanners exit 1 when they find something
        sys.stderr.write(r.stderr)
        raise S.Untrusted(f"{Path(cmd[0]).name} failed with exit {r.returncode}")
    try:
        return json.loads(r.stdout)
    except ValueError as exc:
        raise S.Untrusted(f"{Path(cmd[0]).name}: no report") from exc


def grype(sbom: Path) -> dict:
    # Its own age limit is five days; ours is in sources.py, and the database is not changed between two scans.
    return run(["grype", "-c", NO_CONFIG, f"sbom:{sbom.resolve()}", "-o", "json", "-q"], {**os.environ, "GRYPE_CHECK_FOR_APP_UPDATE": "false"})


def markdown(kind: str, parts: dict, asked: dict | None = None) -> str:
    lines = [f"# Scan: {kind}", ""]
    if asked:
        lines += ["Asked with: " + json.dumps(asked, sort_keys=True), ""]
    for name, p in parts.items():
        lines.append(f"## {name}: {'PASS' if p['ok'] else 'FAIL'}")
        lines.append(f"Findings by severity: {json.dumps(p['counts'])}; blocking {len(p['blocking'])}, "
                     f"waived {len(p['waived'])}, exceptions that do not count {len(p['invalid_exceptions'])}.")
        for f in p["failures"]:
            lines.append(f"- NOT COMPLETE {f}")
        for b in p["blocking"]:
            lines.append(f"- BLOCKING {b['package']} {b['version']} {', '.join(b['ids'][:4])} ({b.get('severity')}"
                         f"{'; KNOWN TO BE EXPLOITED ' + ', '.join(b['exploited']) if b['exploited'] else ''}; fix {b.get('fix') or '?'}; {b['why']})")
        for w in p["invalid_exceptions"]:
            lines.append(f"- exception {w['package']} {w['version']} does not count: {'; '.join(w['problems'])}")
        for w in p["unused_waivers_in_scope"]:
            lines.append(f"- unused waiver {w['package']} {w['version']} (expires {w['expires']}): remove it")
        lines.append("")
    return "\n".join(lines)


def scan(args, now: dt.datetime) -> tuple[dict, dict]:
    kev, waivers, op = S.load_kev(args.kev, now), X.load(), X.operational()
    asked: dict = {"kev": kev.record, "scanned_at": now.strftime("%Y-%m-%dT%H:%M:%SZ")}
    parts = {}
    if args.kind == "deps":
        files = [p.resolve() for p in args.paths] or dependency_files(ROOT)
        raw, asked["scanner"] = osv_scan(files, args.out / "osv", now)
        parts = deps_parts(raw, files, ROOT, kev, now, waivers)
        (args.out / "osv-raw.json").write_text(json.dumps(raw, indent=1))
        return asked, parts
    first = grype(S.CANARIES)
    asked["canaries_found"], asked["scanner"] = S.check_canaries(first), S.database(first, now)

    def same_database(raw: dict) -> dict:
        if S.database(raw, now) != asked["scanner"]:
            raise S.Untrusted("the database changed between the canaries and the scan")
        return raw
    if args.kind == "images":
        for sbom in args.paths:
            name = sbom.name.removeprefix("pdr-").removesuffix(".spdx.json")
            packages = sbom_packages(json.loads(sbom.read_text()))
            findings = grype_findings(same_database(grype(sbom)))
            res = judge(findings, f"image:{name}", image_blocking, waivers, now, kev, args.arch, op,
                        [] if packages else ["the SBOM names no package that the scanner can look up"])
            parts[name] = {**res, "packages": packages, "counts": severity_counts(findings), "findings": findings}
        return asked, parts
    if len(args.paths) != 1 or not re.fullmatch(r"[A-Za-z0-9._-]+", args.name or ""):
        raise S.Untrusted("artifact: one path and a --name")
    seen = O.observe(args.paths[0])
    register = json.loads(EMBEDDED.read_text())
    components, gaps = resolve(seen, register)
    sbom = args.out / f"embedded-{args.name}.cdx.json"
    sbom.write_text(json.dumps(cyclonedx(args.name, components), indent=1) + "\n")
    (args.out / f"observation-{args.name}.json").write_text(json.dumps(seen, indent=1) + "\n")
    findings = []
    if components:
        gaps += without_data(components, Path(first["descriptor"]["db"]["status"]["path"]))
        files = {(c["name"], c["version"]): c for c in components}
        for f in grype_findings(same_database(grype(sbom))):
            c = files.get((f["package"], f["version"]), {})
            findings.append({**f, "files": c.get("files", []), "inside": c.get("owners", [])})
    cover = coverage(seen, gaps, register)
    res = judge(findings, f"artifact:{args.name}", image_blocking, waivers, now, kev, args.arch, op, cover["gaps"])
    parts[args.name] = {**res, "subject_sha256": seen["subject_sha256"], "components": len(components), "coverage": cover,
                        "counts": severity_counts(findings), "findings": findings}
    return asked, parts


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("kind", choices=["deps", "images", "artifact"])
    ap.add_argument("paths", nargs="*", type=Path)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--kev", type=Path, required=True, help="the snapshot fetched by sources.py kev")
    ap.add_argument("--arch", choices=["amd64", "arm64", "any"], default="any")
    ap.add_argument("--name", help="artifact: its name in the report and in the exceptions")
    args = ap.parse_intermixed_args(argv)  # the paths come after the options: refused by parse_args before Python 3.13
    args.out.mkdir(parents=True, exist_ok=True)
    label = args.kind if args.kind != "artifact" else f"artifact-{args.name}"
    try:
        asked, parts = scan(args, dt.datetime.now(dt.UTC))
        error = None if parts else "nothing was scanned"
    except (S.Untrusted, O.Unreadable, OSError, ValueError, KeyError, TypeError) as exc:
        asked, parts, error = {}, {}, f"{type(exc).__name__}: {exc}"
    summary = {"kind": args.kind, "architecture": args.arch, "asked_with": asked, "error": error,
               "ok": error is None and all(p["ok"] for p in parts.values()), "parts": parts}
    (args.out / f"scan-{label}.json").write_text(json.dumps(summary, indent=1) + "\n")
    text = markdown(label, parts, asked) + (f"\nFAIL, no usable scan: {error}\n" if error else "")
    (args.out / f"scan-{label}.md").write_text(text)
    print(text)
    return 0 if summary["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
