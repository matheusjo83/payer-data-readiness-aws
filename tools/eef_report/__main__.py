"""Derived EEF reports, offline.

    python -m tools.eef_report extract --evidence ~/.pdr/evidence --github SNAPSHOT --out DIR/facts
    python -m tools.eef_report report --facts DIR/facts --out DIR
    python -m tools.eef_report fixture --out DIR
    python -m tools.eef_report png --dir DIR --out DIR        (needs requirements-png.txt)
    python -m tools.eef_report verify --dir REPORT_DIR        (every format says the same; PNG too when present)
    python -m tools.eef_report package --dir DIR --out FILE.zip
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import shutil
import sys
import zipfile
from pathlib import Path

from tools.eef_report import NAME, VERSION, cec, cicd, consistency, extract, figures, page
from tools.security.sanitize import Sanitizer

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
FIXTURE = "docs/evidence/v0.8.0/evidence-collector/fixture-aws/v0.8.0-rc.1/C1-smoke/smoke-01011000-fixture"
FULL = "v0.8.0-rc.7"  # the report that also carries the history, effort and CI/CD sections


def dump(doc) -> str:
    return json.dumps(doc, indent=1, sort_keys=True, ensure_ascii=False) + "\n"


def write(path: Path, text: str) -> None:
    """Nothing leaves without passing the repository's sanitizer; a hit is an error, not a fix."""
    s = Sanitizer()
    s.text(text)
    if sum(s.counts.values()):
        raise SystemExit(f"{path}: refused, sensitive values found: {dict(s.counts)}")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def manifest(out: Path, sources: list[dict]) -> None:
    files = {q.relative_to(out).as_posix(): hashlib.sha256(q.read_bytes()).hexdigest()
             for q in sorted(out.rglob("*")) if q.is_file() and q.name != "MANIFEST.json"}
    write(out / "MANIFEST.json", dump({"kind": "derived", "generator": {"name": NAME, "version": VERSION}, "files": files, "sources": sources}))


def write_report(out: Path, f: dict, figs: list, history=None, booked=None) -> None:
    for d in ("figures", "tables"):  # generated folders: a figure no longer drawn must not stay
        shutil.rmtree(out / d, ignore_errors=True)
    for g in figs + (history[2] if history else []):
        write(out / f"figures/{g.id}.svg", g.svg)
        buf = io.StringIO()
        csv.writer(buf, lineterminator="\n").writerows(g.table)
        write(out / f"tables/{g.id}.csv", buf.getvalue())
    write(out / "report.html", page.report(f, figs, history, booked))


def cmd_extract(a) -> None:
    for spec in json.loads((HERE / "attempts.json").read_text())["attempts"]:
        f, original = extract.attempt_facts(spec, a.evidence, a.github)
        write(a.out / f"{f['version']}.json", dump(f))
        if original:
            write(a.out / f"{f['version']}.cec.json", dump(cec.derive(original, f)))
    write(a.out / "ledger.json", (ROOT / "cost/campaign-ledger.json").read_text())  # as it stood: a later bill must not rewrite this report
    write(a.out / "cicd.json", dump(cicd.summarize(a.github)))


def cmd_report(a) -> None:
    fs = [json.loads(q.read_text()) for q in sorted(a.facts.glob("v*.json")) if not q.name.endswith(".cec.json")]
    ci = json.loads((a.facts / "cicd.json").read_text())
    ledger = json.loads((a.facts / "ledger.json").read_text())
    booked = {e["candidate"]: e for e in ledger["estimated"]}
    hist = figures.history_figures(fs, ci, ledger, fs[-1]["cost_model"]["allocation_usd"])
    for f in fs:
        out = a.out / f["version"]
        write_report(out, f, figures.run_figures(f, booked.get(f["version"])), (fs, ci, hist) if f["version"] == FULL else None, booked.get(f["version"]))
        derived = a.facts / f"{f['version']}.cec.json"
        if derived.exists():
            write(out / "cec.json", derived.read_text())
        manifest(out, f["sources"])


def cmd_fixture(a) -> None:
    f = fixture_facts()
    write_report(a.out, f, figures.run_figures(f, None))
    manifest(a.out, f["sources"])


def fixture_facts() -> dict:
    return extract.attempt_facts({"version": "v0.8.0-rc.1 (fixture)", "run_id": "fixture", "package": FIXTURE, "reached": "simulation"}, ROOT, None)[0]


def cmd_png(a) -> None:
    import resvg_py  # optional: requirements-png.txt
    for q in sorted(a.dir.rglob("figures/*.svg")):
        out = a.out / q.relative_to(a.dir).parent.parent / "png" / f"{q.stem}.png"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(bytes(resvg_py.svg_to_bytes(svg_path=str(q), zoom=a.zoom, dpi=300, font_dirs=[a.fonts], font_family="DejaVu Sans")))


def cmd_verify(a) -> None:
    bad = consistency.check(a.dir, png=(a.dir / "png").is_dir())
    if bad:
        raise SystemExit("\n".join(bad))
    print(f"{a.dir}: HTML, SVG, CSV{', PNG' if (a.dir / 'png').is_dir() else ''} and derived document agree")


def cmd_package(a) -> None:
    files = [q for q in sorted(a.dir.rglob("*")) if q.is_file()]
    for q in files:
        if q.suffix != ".png":
            s = Sanitizer()
            s.text(q.read_text())
            if sum(s.counts.values()):
                raise SystemExit(f"{q}: refused, sensitive values found")
    sums = "".join(f"{hashlib.sha256(q.read_bytes()).hexdigest()}  {q.relative_to(a.dir).as_posix()}\n" for q in files)
    with zipfile.ZipFile(a.out, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in [(q.relative_to(a.dir).as_posix(), q.read_bytes()) for q in files] + [("SHA256SUMS", sums.encode())]:
            z.writestr(zipfile.ZipInfo(name, (2026, 1, 1, 0, 0, 0)), data, zipfile.ZIP_DEFLATED)
    print(f"{a.out}: {len(files) + 1} files, sha256 {hashlib.sha256(a.out.read_bytes()).hexdigest()}")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="tools.eef_report", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name, fn, opts in (("extract", cmd_extract, ("evidence", "github", "out")), ("report", cmd_report, ("facts", "out")),
                           ("fixture", cmd_fixture, ("out",)), ("png", cmd_png, ("dir", "out")), ("verify", cmd_verify, ("dir",)), ("package", cmd_package, ("dir", "out"))):
        c = sub.add_parser(name)
        for o in opts:
            c.add_argument(f"--{o}", type=Path, required=True)
        c.set_defaults(fn=fn)
        if name == "png":
            c.add_argument("--zoom", type=float, default=2.5, help="2.5 gives 2400 px of width")
            c.add_argument("--fonts", default="/usr/share/fonts/truetype/dejavu")
    a = ap.parse_args(argv)
    a.fn(a)
    return 0


if __name__ == "__main__":
    sys.exit(main())
