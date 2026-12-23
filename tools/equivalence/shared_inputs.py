#!/usr/bin/env python3
"""The same Synthea files for the three sides, and a separate check of each side's own generation (method 2, M1).

    pack         after upstream's `make synthea`: the files in one archive, with their manifest
    apply        after a side's own `synthea`: compare its files with the shared ones, record the result
                 (OUT/generation.json), then put the shared files in their place and verify every byte
    portability  the manifests of the two architectures: which files differ, and whether they may

    python tools/equivalence/shared_inputs.py pack --upstream .build/reference --out .build/shared --arch x86_64
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sys
import tarfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from tools.equivalence import snapshot

DATA = Path("data/synthea/fhir")
METHOD = json.loads((HERE / "method.json").read_text())["versions"]["2"]
VARIES, BY_ARCH = (set(METHOD[k]["files"]) for k in ("generator_varies", "architecture_differs"))


def describe(d: Path) -> dict[str, dict]:
    """Per file: the bytes, the content whatever the order of its lines, and the resources by ID."""
    out = {}
    for p in sorted(x for x in d.iterdir() if x.is_file()):
        one = {"bytes_sha256": snapshot.sha256(p)}
        if p.suffix == ".ndjson":
            with p.open() as f:
                ids = sorted(json.loads(line).get("id", "") for line in f if line.strip())
            one |= {"content_sha256": snapshot.sorted_lines_sha256(p), "resources": len(ids),
                    "ids_sha256": hashlib.sha256("\n".join(ids).encode()).hexdigest()}
        else:
            one["content_sha256"] = snapshot.canonical_parameters_sha256(p) if p.name == "parameters.json" else snapshot.sha256(p)
        out[p.name] = one
    return out


def problems(own: dict, shared: dict, varies: set[str], *, ids: bool) -> list[str]:
    """Differences between two generations that the method does not allow."""
    found = [f"{n}: only in one of them" for n in sorted(own.keys() ^ shared.keys())]
    for n in sorted(own.keys() & shared.keys()):
        a, b = own[n], shared[n]
        if a["content_sha256"] == b["content_sha256"]:
            continue
        if n not in varies:
            found.append(f"{n}: content differs")
        elif a.get("resources") != b.get("resources"):
            found.append(f"{n}: {a.get('resources')} resources against {b.get('resources')}")
        elif ids and a.get("ids_sha256") != b.get("ids_sha256"):
            found.append(f"{n}: other resource IDs")
    return found


def changed_fields(own: Path, shared: Path) -> dict:
    """What differs in a file that may vary: how many resources, and in which fields."""
    def load(p):
        with p.open() as f:
            return {r.get("id"): r for r in map(json.loads, filter(str.strip, f))}

    def flat(v, path=""):
        if isinstance(v, dict | list):
            for k, x in v.items() if isinstance(v, dict) else ((None, x) for x in v):
                yield from flat(x, f"{path}[]" if k is None else f"{path}.{k}".lstrip("."))
        else:
            yield path, v

    a, b = load(own), load(shared)
    fields, changed = {}, 0
    for i in a.keys() & b.keys():
        if a[i] != b[i]:
            changed += 1
            for path, _ in set(flat(a[i])) ^ set(flat(b[i])):
                fields[path] = fields.get(path, 0) + 1
    return {"only_own": len(a.keys() - b.keys()), "only_shared": len(b.keys() - a.keys()), "changed": changed, "fields": dict(sorted(fields.items()))}


def pack(upstream: Path, out: Path, arch: str) -> dict:
    src = upstream / DATA
    files = describe(src)
    if not files:
        raise SystemExit(f"no Synthea data in {src}")
    out.mkdir(parents=True, exist_ok=True)
    with tarfile.open(out / "synthea.tar.gz", "w:gz", compresslevel=1) as t:
        for n in files:
            t.add(src / n, arcname=n)
    settings = json.loads((upstream / "data/synthea/settings.json").read_text())
    doc = {"schema": "pdr-shared-synthea/1", "arch": arch, "settings": settings, "archive_sha256": snapshot.sha256(out / "synthea.tar.gz"), "files": files}
    (out / "manifest.json").write_text(json.dumps(doc, indent=1, sort_keys=True) + "\n")
    return doc


def apply(upstream: Path, shared: Path, out: Path) -> dict:
    manifest = json.loads((shared / "manifest.json").read_text())
    if snapshot.sha256(shared / "synthea.tar.gz") != manifest["archive_sha256"]:
        raise SystemExit("the shared Synthea archive is not the one its manifest describes")
    target = upstream / DATA
    new = target.with_name("fhir.shared")
    shutil.rmtree(new, ignore_errors=True)
    new.mkdir()
    with tarfile.open(shared / "synthea.tar.gz") as t:
        t.extractall(new, filter="data")
    if describe(new) != manifest["files"]:
        raise SystemExit("the shared Synthea files are not those of the manifest")
    own = describe(target)
    settings = json.loads((upstream / "data/synthea/settings.json").read_text())
    bad = problems(own, manifest["files"], VARIES, ids=False)
    if settings != manifest["settings"]:
        bad.append("generator settings differ")
    differs = {n: changed_fields(target / n, new / n) for n in sorted(VARIES & own.keys() & manifest["files"].keys())
               if own[n]["content_sha256"] != manifest["files"][n]["content_sha256"]}
    shutil.rmtree(target)
    new.rename(target)
    doc = {"schema": "pdr-generation/1", "shared_arch": manifest["arch"], "archive_sha256": manifest["archive_sha256"], "problems": bad, "varied": differs,
           "own": {n: f["content_sha256"] for n, f in own.items()}, "shared": {n: f["content_sha256"] for n, f in manifest["files"].items()}}
    out.mkdir(parents=True, exist_ok=True)
    (out / "generation.json").write_text(json.dumps(doc, indent=1, sort_keys=True) + "\n")
    return doc


def portability(manifests: list[Path], out: Path) -> dict:
    a, b = (json.loads(p.read_text()) for p in manifests)
    differing = sorted(n for n in a["files"].keys() & b["files"].keys() if a["files"][n]["content_sha256"] != b["files"][n]["content_sha256"])
    bad = problems(a["files"], b["files"], VARIES | BY_ARCH, ids=False)
    bad += [p for p in problems({n: a["files"][n] for n in BY_ARCH & a["files"].keys()}, {n: b["files"][n] for n in BY_ARCH & b["files"].keys()},
                                BY_ARCH, ids=True) if p not in bad]
    bad += ["two manifests of the same architecture"] if a["arch"] == b["arch"] else []
    bad += ["generator settings differ"] if a["settings"] != b["settings"] else []
    doc = {"schema": "pdr-generation-portability/1", "architectures": [a["arch"], b["arch"]], "differing_files": differing, "problems": bad, "passed": not bad}
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(doc, indent=1) + "\n")
    return doc


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="do", required=True)
    for name in ("pack", "apply", "portability"):
        p = sub.add_parser(name)
        p.add_argument("--out", type=Path, required=True)
        if name == "portability":
            p.add_argument("manifests", type=Path, nargs=2)
        else:
            p.add_argument("--upstream", type=Path, required=True)
            p.add_argument(*(("--arch",) if name == "pack" else ("--shared",)), required=True, **({} if name == "pack" else {"type": Path}))
    args = ap.parse_args(argv)
    if args.do == "pack":
        doc = pack(args.upstream, args.out, args.arch)
        print(f"{len(doc['files'])} files packed for {args.arch}, archive {doc['archive_sha256'][:12]}")
        return 0
    doc = apply(args.upstream, args.shared, args.out) if args.do == "apply" else portability(args.manifests, args.out)
    print(json.dumps({k: doc[k] for k in ("problems", "varied", "differing_files") if k in doc}))
    return 1 if doc["problems"] else 0


if __name__ == "__main__":
    sys.exit(main())
