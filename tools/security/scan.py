#!/usr/bin/env python3
"""Dependency and image scan gates (0.4-03, 0.4-04, D-37).

    scan.py deps   --out DIR REQUIREMENTS...   OSV-Scanner on the pinned versions (--no-resolve)
    scan.py images --out DIR SBOM...           Grype on each image SBOM (pdr-NAME.spdx.json)

Blocking: in `deps`, any finding of CVSS >= 7.0 or of unknown score; in `images`, any Critical
finding; in both, an expired waiver. Every finding is kept in the report (scan-*.json and a
Markdown summary); waivers live in tools/security/waivers.json.

Why --no-resolve: OSV-Scanner's own resolution of unpinned transitive dependencies reported
versions that are not installed (measured 2026-12-08: pillow 9.5.0 and pyarrow 9.0.0 where the
images hold 11.3.0 and 25.0.1). What is installed is scanned through the image SBOMs instead.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
WAIVERS = ROOT / "tools/security/waivers.json"
DEPS_BLOCKING_CVSS = 7.0


def load_waivers(path: Path = WAIVERS) -> list[dict]:
    return json.loads(path.read_text())["waivers"]


def waived(waivers: list[dict], scope: str, package: str, version: str, ids: list[str]) -> dict | None:
    for w in waivers:
        if w["scope"] == scope and w["package"] == package and w["version"] == version and set(ids) & set(w["ids"]):
            return w
    return None


def expired(waivers: list[dict], today: dt.date) -> list[dict]:
    return [w for w in waivers if dt.date.fromisoformat(w["expires"]) < today]


def osv_findings(report: dict) -> list[dict]:
    out = []
    for result in report.get("results", []):
        source = result["source"]["path"]
        for p in result.get("packages", []):
            for g in p.get("groups", []):
                score = g.get("max_severity") or ""
                out.append({"source": source, "package": p["package"]["name"], "version": p["package"]["version"],
                            "ids": g["ids"], "aliases": g.get("aliases", []),
                            "cvss": float(score) if score else None})
    return out


def grype_findings(report: dict) -> list[dict]:
    out = []
    for m in report.get("matches", []):
        v, a = m["vulnerability"], m["artifact"]
        out.append({"package": a["name"], "version": a["version"], "type": a.get("type"), "ids": [v["id"]],
                    "severity": v["severity"], "fix": v.get("fix", {}).get("versions") or [],
                    "fix_state": v.get("fix", {}).get("state")})
    return out


def judge(findings: list[dict], scope_of, blocking, waivers: list[dict], today: dt.date) -> dict:
    blocked, accepted = [], []
    for f in findings:
        if not blocking(f):
            continue
        w = waived(waivers, scope_of(f), f["package"], f["version"], f["ids"])
        (accepted if w else blocked).append({**f, "scope": scope_of(f), **({"waiver_expires": w["expires"]} if w else {})})
    used = {(a["scope"], a["package"], a["version"]) for a in accepted}
    scopes = {scope_of(f) for f in findings}
    stale = [w for w in waivers if w["scope"] in scopes and (w["scope"], w["package"], w["version"]) not in used]
    exp = expired(waivers, today)
    return {"blocking": blocked, "waived": accepted, "expired_waivers": exp,
            "unused_waivers_in_scope": stale, "ok": not blocked and not exp}


def deps_blocking(f: dict) -> bool:
    return f["cvss"] is None or f["cvss"] >= DEPS_BLOCKING_CVSS


def image_blocking(f: dict) -> bool:
    return f["severity"] == "Critical"


def severity_counts(findings: list[dict], key: str) -> dict:
    counts: dict[str, int] = {}
    for f in findings:
        k = str(f.get(key))
        counts[k] = counts.get(k, 0) + 1
    return dict(sorted(counts.items()))


def markdown(kind: str, parts: dict) -> str:
    lines = [f"# Scan: {kind}", ""]
    for name, p in parts.items():
        lines.append(f"## {name}: {'PASS' if p['ok'] else 'FAIL'}")
        lines.append(f"Findings by severity: {json.dumps(p['counts'])}; blocking {len(p['blocking'])}, "
                     f"waived {len(p['waived'])}, expired waivers {len(p['expired_waivers'])}.")
        for b in p["blocking"]:
            lines.append(f"- BLOCKING {b['package']} {b['version']} {', '.join(b['ids'])} "
                         f"({b.get('severity') or b.get('cvss')}; fix {b.get('fix') or '?'})")
        for w in p["unused_waivers_in_scope"]:
            lines.append(f"- unused waiver {w['package']} {w['version']} (expires {w['expires']}): remove it")
        lines.append("")
    return "\n".join(lines)


def run(cmd: list[str]) -> dict:
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode not in (0, 1):  # both scanners exit 1 when they find something
        sys.stderr.write(r.stderr)
        raise SystemExit(f"{cmd[0]} failed with exit {r.returncode}")
    return json.loads(r.stdout)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("kind", choices=["deps", "images"])
    ap.add_argument("paths", nargs="+", type=Path)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--today", type=dt.date.fromisoformat, default=dt.datetime.now(dt.UTC).date())
    args = ap.parse_args(argv)
    args.out.mkdir(parents=True, exist_ok=True)
    waivers = load_waivers()
    parts = {}
    if args.kind == "deps":
        cmd = ["osv-scanner", "scan", "source", "--no-resolve", "--format", "json"]
        for p in args.paths:
            cmd += ["-L", str(p)]
        raw = run(cmd)
        findings = osv_findings(raw)
        res = judge(findings, lambda f: "deps", deps_blocking, waivers, args.today)
        parts["pinned requirements"] = {**res, "counts": severity_counts(findings, "cvss"), "findings": findings}
        (args.out / "osv-raw.json").write_text(json.dumps(raw, indent=1))
    else:
        for sbom in args.paths:
            name = sbom.name.removeprefix("pdr-").removesuffix(".spdx.json")
            raw = run(["grype", f"sbom:{sbom}", "-o", "json", "-q"])
            findings = grype_findings(raw)
            res = judge(findings, lambda f, n=name: f"image:{n}", image_blocking, waivers, args.today)
            parts[name] = {**res, "counts": severity_counts(findings, "severity"), "findings": findings}
    summary = {"kind": args.kind, "date": args.today.isoformat(), "ok": all(p["ok"] for p in parts.values()),
               "parts": parts}
    (args.out / f"scan-{args.kind}.json").write_text(json.dumps(summary, indent=1) + "\n")
    (args.out / f"scan-{args.kind}.md").write_text(markdown(args.kind, parts))
    print(markdown(args.kind, {k: {**v, "findings": None} for k, v in parts.items()}))
    return 0 if summary["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
