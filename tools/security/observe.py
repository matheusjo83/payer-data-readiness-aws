#!/usr/bin/env python3
"""What the bytes of an artifact say it has inside, read without asking any list (0.8-109, D-125).

    python tools/security/observe.py ARTIFACT [--out FILE]

A package scanner lists packages. A library compiled into another package, a Java archive used as an input or a
DuckDB extension has no entry of its own there. This reads the files themselves:

  names   what names itself: Java's pom.properties, embedded SBOMs, paths of Rust's libraries, JavaScript banners and,
          in machine code, texts that only one library leaves (marks.json), each with the package that owns the file
  files   machine code, Java and JavaScript, each with its SHA-256: what has to be explained by somebody

ARTIFACT is a directory, a zip (wheel, JAR, Lambda package) or a tar (`docker export` of an image). Files that a
Debian package installed, unchanged by its own list of MD5 sums, are left to the package scanner, which knows them by
that package. Java classes are counted, not
listed: a class says nothing of its library, and only pom.properties names it here.

It finds what it knows how to read. A library without a mark goes unseen, so machine code in which nothing was
recognized is reported as unexplained, never as clean. Nothing that is read runs. Standard library only.

The document has the fields of the original project's contract (`subject_sha256`, `names`, `files`) plus `owner` and
`purl`. It is provisional: the reader of the contract's final version replaces it (docs/29-security-gate.md).
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import re
import sys
import tarfile
import zipfile
from collections.abc import Iterator
from pathlib import Path

MARKS = json.loads((Path(__file__).resolve().parent / "marks.json").read_text())["marks"]
MOST, DEPTH = 8 * 2**30, 3  # bytes read of one artifact; archives inside archives
NATIVE = (b"\x7fELF", b"MZ", b"!<arch>\n", b"\xcf\xfa\xed\xfe")
ARCHIVES = (".jar", ".war", ".whl", ".zip", ".egg")
RUST = re.compile(rb"[/\\]([A-Za-z][A-Za-z0-9_]*(?:-[A-Za-z][A-Za-z0-9_]*)*)-(\d+\.\d+\.\d+(?:[-+][A-Za-z0-9.+-]+)?)[/\\]src[/\\]")
BANNER = re.compile(r"/\*!?[\s*]*(?:@license\s+)?@?([A-Za-z][\w./-]*?)(?:\.js|JS)?\s+[vV]?(\d+\.\d+\.\d+[\w.-]*)")
INFO = re.compile(r"^(.*/)?([^/]+)-([^/-]+)\.dist-info/RECORD$")


class Unreadable(Exception):
    """Nothing can be said about what the artifact has."""


def kind_of(name: str, data: bytes) -> str | None:
    low = name.lower()
    if low.endswith(".class"):
        return "class"
    if low.endswith((".jar", ".war")):
        return "java"
    if data.startswith(NATIVE) or low.endswith((".pyd", ".dll", ".wasm")) or data.startswith(b"\0asm"):
        return "native"
    if low.endswith((".js", ".mjs", ".cjs")) or (low.endswith((".html", ".htm")) and b"<script" in data.lower()):
        return "web"
    return "archive" if low.endswith(ARCHIVES) else None


def _zip(z: zipfile.ZipFile) -> Iterator[tuple[str, bytes]]:
    for i in z.infolist():
        if not i.is_dir():
            yield i.filename, z.read(i)


def members(path: Path) -> Iterator[tuple[str, bytes]]:
    if path.is_dir():
        for p in sorted(path.rglob("*")):
            if p.is_file() and not p.is_symlink():
                yield p.relative_to(path).as_posix(), p.read_bytes()
    elif zipfile.is_zipfile(path):
        with zipfile.ZipFile(path) as z:
            yield from _zip(z)
    elif tarfile.is_tarfile(path):
        with tarfile.open(path) as t:
            for m in t:
                if m.isfile():
                    yield m.name.removeprefix("./"), t.extractfile(m).read()
    else:
        yield path.name, path.read_bytes()


def digest_of(path: Path) -> str:
    """Of the file, or of the sorted list of a directory's files."""
    if path.is_dir():
        lines = [f"{hashlib.sha256(d).hexdigest()}  {n}\n" for n, d in members(path)]
        return hashlib.sha256("".join(lines).encode()).hexdigest()
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def names_in(name: str, data: bytes, kind: str | None) -> Iterator[tuple[str, str | None, str]]:
    """(name, version, package URL without version)."""
    last = name.rsplit("/", 1)[-1]
    if last == "pom.properties":
        said = dict(re.findall(r"^\s*(\w+)\s*=\s*(\S+)\s*$", data.decode(errors="replace"), re.MULTILINE))
        if not said.get("artifactId"):
            raise Unreadable(f"{name}: a pom.properties without a name")
        yield said["artifactId"], said.get("version"), f"pkg:maven/{said.get('groupId', '')}/{said['artifactId']}"
    elif ".dist-info/sboms/" in name and last.endswith(".json"):
        try:
            for c in json.loads(data).get("components", []):
                yield c["name"], c.get("version"), str(c.get("purl") or f"pkg:generic/{c['name']}").split("@")[0]
        except (ValueError, KeyError, TypeError, AttributeError) as exc:
            raise Unreadable(f"{name}: an embedded SBOM that was not understood") from exc
    if kind == "web":
        for n, v in set(BANNER.findall(data.decode(errors="replace"))):
            yield n, v, f"pkg:npm/{n}"
    elif kind == "native":
        for n, v in set(RUST.findall(data)):
            yield n.decode(), v.decode(), f"pkg:cargo/{n.decode()}"
        for n, mark in MARKS.items():
            if mark["text"].encode() in data:
                found = {v.decode() for v in re.findall(mark["version"].encode(), data)} if "version" in mark else set()
                if found or not mark.get("only_with_version"):
                    for v in found or {None}:
                        yield n, v, f"pkg:generic/{n}"


def _bare(path: str) -> str:
    return path.lstrip("/").removeprefix("usr/")  # /lib is /usr/lib in the images


def observe(path: Path) -> dict:
    names: set[tuple] = set()
    files: dict[str, tuple[str, str]] = {}
    owners: dict[str, str] = {}
    debian: dict[str, str] = {}  # path to MD5, as dpkg recorded it
    md5: dict[str, str] = {}
    classes: list[str] = []
    total = count = 0

    def look(place: str, data: bytes, depth: int) -> None:
        nonlocal total
        total += len(data)
        if total > MOST or depth > DEPTH:
            raise Unreadable("too large, or too many archives inside one another")
        name = place.rsplit("!", 1)[-1]
        kind = kind_of(name, data)
        if kind == "class":
            classes.append(place)
        elif kind and kind != "archive" and depth == 0:
            files[place] = (kind, hashlib.sha256(data).hexdigest())
            md5[place] = hashlib.md5(data, usedforsecurity=False).hexdigest()
        for found in names_in(name, data, kind):
            names.add((*found, place))
        if name.lower().endswith(ARCHIVES):
            try:
                with zipfile.ZipFile(io.BytesIO(data)) as z:
                    for inner, part in _zip(z):
                        look(f"{place}!{inner}", part, depth + 1)
            except zipfile.BadZipFile as exc:
                raise Unreadable(f"{place}: not the archive its name says") from exc
            except RuntimeError:  # encrypted: nobody can say here what it has, so somebody has to
                files[place] = ("archive", hashlib.sha256(data).hexdigest())

    try:
        for name, data in members(path):
            count += 1
            if m := INFO.match(name):
                base, dist, version = m.groups()
                for row in csv.reader(io.StringIO(data.decode(errors="replace"))):
                    if row:
                        owners[(base or "") + row[0]] = f"{re.sub(r'[-_.]+', '-', dist).lower()}=={version}"
            elif re.fullmatch(r"var/lib/dpkg/info/[^/]+\.md5sums", name):
                for line in data.decode(errors="replace").splitlines():
                    value, _, file = line.partition("  ")
                    debian[_bare(file)] = value
            look(name, data, 0)
    except (OSError, EOFError, tarfile.TarError, zipfile.BadZipFile, RuntimeError, ValueError) as exc:
        raise Unreadable(type(exc).__name__) from exc
    if not count:
        raise Unreadable("nothing inside")

    def owner(place: str) -> str:
        top = place.split("!", 1)[0]
        if top.endswith(".duckdb_extension"):
            return "duckdb-extension:" + top.rsplit("/", 1)[-1].removesuffix(".duckdb_extension")
        return owners.get(top, "")

    # A file put later in the place of a package's is not the package's.
    known = {p for p in files if debian.get(_bare(p)) == md5.get(p, "")}
    out = [{"name": n, "version": v, "where": w, "purl": u, "owner": owner(w)} for n, v, u, w in names
           if w.split("!", 1)[0] not in known]
    named = {o["where"].split("!", 1)[0] for o in out}
    return {"subject_sha256": digest_of(path), "files_read": count, "debian_files": len(known), "java_classes": len(classes),
            "names": sorted(out, key=lambda o: (o["name"], o["version"] or "", o["where"])),
            "files": [{"path": p, "kind": k, "sha256": d, "owner": owner(p), "named": p in named}
                      for p, (k, d) in sorted(files.items()) if p not in known]}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("artifact", type=Path)
    ap.add_argument("--out", type=Path)
    a = ap.parse_args(argv)
    try:
        doc = observe(a.artifact)
    except Unreadable as exc:
        print(f"not read: {exc}", file=sys.stderr)
        return 1
    text = json.dumps(doc, indent=1) + "\n"
    a.out.write_text(text) if a.out else print(text, end="")
    print(f"{len(doc['names'])} names, {len(doc['files'])} files, {sum(not f['named'] for f in doc['files'])} unexplained", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
