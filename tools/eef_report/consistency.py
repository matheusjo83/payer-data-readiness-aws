"""One set of values in every format: the HTML, SVG, PNG, CSV and derived contract document of a report
folder must agree. `check` returns the disagreements; an empty list means they agree."""

from __future__ import annotations

import csv
import hashlib
import json
import re
import struct
from html import unescape
from pathlib import Path


def _texts(svg: str) -> str:
    return " ".join(unescape(t) for t in re.findall(r"<text[^>]*>([^<]*)", svg))


def _tables(html: str) -> dict[str, list[list[str]]]:
    out = {}
    for fid, body in re.findall(r'<figure id="fig-([\w-]+)">(.*?)</figure>', html, re.DOTALL):
        out[fid] = [[unescape(c).replace(",", "") for c in re.findall(r"<t[hd][^>]*>(.*?)</t[hd]>", row, re.DOTALL)]
                    for row in re.findall(r"<tr>(.*?)</tr>", body.split("<details>", 1)[1], re.DOTALL)]
    return out


def check(d: Path, png: bool = False) -> list[str]:
    bad: list[str] = []
    html = (d / "report.html").read_text()
    svgs = {p.stem: p.read_text() for p in sorted((d / "figures").glob("*.svg"))}
    rows = {p.stem: list(csv.reader(p.open())) for p in sorted((d / "tables").glob("*.csv"))}
    shown = _tables(html)
    if not set(svgs) == set(rows) == set(shown):
        bad.append(f"figures differ: svg {sorted(svgs)}, csv {sorted(rows)}, html {sorted(shown)}")
    for name, svg in svgs.items():
        if svg not in html:
            bad.append(f"{name}: the HTML does not hold the same SVG")
        if [[c.replace(",", "") for c in r] for r in rows.get(name, [])] != shown.get(name):
            bad.append(f"{name}: the HTML table differs from the CSV")
        if png:
            p = d / f"png/{name}.png"
            size = struct.unpack(">II", p.read_bytes()[16:24]) if p.exists() else (0, 0)
            w, h = (float(x) for x in re.search(r'viewBox="0 0 ([\d.]+) ([\d.]+)"', svg).groups())
            if not size[0] or abs(size[1] / size[0] - h / w) > 0.002:
                bad.append(f"{name}: PNG missing or not of this SVG's shape")
    # values drawn: each number of these tables is a label of its figure
    for name, col, fmt in (("fhir", 1, "{:,.0f}"), ("loads", 2, "{:,.0f}"), ("memory", 1, "{:,.0f}"), ("dbt-warnings", 1, "{:,.0f}"), ("cost-service", 1, "{:.4f}")):
        if name in svgs:
            text = _texts(svgs[name])
            bad += [f"{name}: {r[0]} {r[col]} is not in the figure" for r in rows[name][1:] if fmt.format(float(r[col])) not in text]
    if (d / "cec.json").exists():
        bad += _document(json.loads((d / "cec.json").read_text()), rows, html)
    if (d / "MANIFEST.json").exists():
        for rel, digest in json.loads((d / "MANIFEST.json").read_text())["files"].items():
            if not (d / rel).exists() or hashlib.sha256((d / rel).read_bytes()).hexdigest() != digest:
                bad.append(f"MANIFEST: {rel} differs")
    return bad


def _document(doc: dict, rows: dict, html: str) -> list[str]:
    bad = []
    if f"<title>C1-smoke on AWS, {doc['application']['version']}</title>" not in html:
        bad.append("cec: another version")
    fhir = {v["key"].removeprefix("fhir."): v["value"]["value"] for v in doc.get("dataset", {}).get("volume", []) if v["key"].startswith("fhir.")}
    drawn = {r[0].lower(): int(r[1]) for r in rows.get("fhir", [])[1:] if r[0] != "total"}
    if {k.lower(): v for k, v in fhir.items()} != drawn:
        bad.append("cec: FHIR counts differ from the CSV")
    table = {r[0]: r[2:] for r in rows.get("infrastructure", [])[1:]}
    for r in doc["resources"]:
        want = table.get(r["native_type"])
        got = {k: v["value"] for k, v in r["phases"].items()}
        if want is None or str(got["planned"]) != want[0] or str(got.get("provisioned", want[1])) != want[1]:
            bad.append(f"cec: {r['native_type']} differs from the CSV")
        elif "after_cleanup" in got and got["after_cleanup"] != int(want[1]) - int(want[2]):
            bad.append(f"cec: {r['native_type']} after the cleanup differs from the CSV")
    ind = {i["name"]: i["value"] for i in doc["platform"]["aws"]["indicators"]}
    rss = {k: float(v) for k, v in (ind.get("performance.memory_peak_mb") or {}).items()}
    if rss != {r[0]: float(r[1]) for r in rows.get("memory", [])[1:]}:
        bad.append("cec: memory differs from the CSV")
    return bad
