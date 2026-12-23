#!/usr/bin/env python3
"""Remove account IDs, ARNs, endpoints, keys and tokens from logs and evidence (0.4-14, D-44).

Each distinct value is replaced by a stable placeholder (`<account-1>`, `<arn-2>`, ...), the same
for the same value across all files of one run, so a sanitized log stays readable; the counts per
kind go into the evidence. JSON stays JSON (0.8-103): in a JSON document, or a line that is one, each
string is decoded, sanitized and encoded again, also JSON inside a string, and an account ID written as
a number becomes a string. Nothing else in the file changes, not even its layout. Upstream's own redaction runs first and is not changed.

    python tools/security/sanitize.py FILE_OR_DIR... [--report sanitize.json]   (in place)

Fail closed (D-117): each path leaves its place first, and comes back only sanitized and checked
(tools/security/publication.py). If anything fails, the path holds a notice instead and the originals stay
in a private directory that is never published. The exit code is then 1, or 0 if a record that a cleanup job
needs was there and was kept: the cleanup goes on, and the notice and a warning say what is missing.
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
from collections import Counter
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from tools.security.patterns import REPLACE

TOKEN = re.compile(r'"(?:[^"\\]|\\.)*"|-?[0-9]+(?:\.[0-9]+)?(?:[eE][+-]?[0-9]+)?')
MARKUP = (".svg", ".html", ".xml")  # "<arn-1>" would be a tag there
AFTER_NAME = re.compile(r"\s*:")
SECRET_NAME = re.compile(r"(?i)(?:aws_?)?(?:secret_?access_?key|session_?token)")


def is_json(text: str) -> bool:
    """An object or an array: a bare word or number is ordinary text."""
    if not text.lstrip().startswith(("{", "[")):
        return False
    try:
        json.loads(text)
    except (ValueError, RecursionError):
        return False
    return True


class Sanitizer:
    def __init__(self, known: dict[str, str] | None = None):
        """known: {value: kind} of literal values to replace wherever they are, besides the patterns."""
        self.known, self.markup = dict(known or {}), False
        self.placeholders: dict[tuple[str, str], str] = {}
        self.counts: Counter = Counter()

    def _placeholder(self, kind: str, value: str) -> str:
        key = (kind, value)
        if key not in self.placeholders:
            n = sum(1 for k in self.placeholders if k[0] == kind) + 1
            self.placeholders[key] = f"<{kind}-{n}>"
        return self.placeholders[key].replace("<", "&lt;").replace(">", "&gt;") if self.markup else self.placeholders[key]

    def _masked(self, kind: str, value: str) -> str:
        self.counts[kind] += 1
        return self._placeholder(kind, value)

    def text(self, text: str, markup: bool = False) -> str:
        if markup:
            self.markup = True
            try:
                return self._plain(text)
            finally:
                self.markup = False
        if is_json(text):
            return self._json(text)
        out, plain = [], []
        for line in text.splitlines(keepends=True):
            if is_json(line):
                out += [self._plain("".join(plain)), self._json(line)]
                plain = []
            else:
                plain.append(line)
        return "".join([*out, self._plain("".join(plain))])

    def _json(self, text: str) -> str:
        name = None  # the last string that was the name of a member

        def token(m):
            nonlocal name
            raw = m.group(0)
            if raw[0] != '"':
                return f'"{self._masked("account", raw)}"' if REPLACE["account"][0].fullmatch(raw) else raw
            value, named = json.loads(raw, strict=False), name
            name = value if AFTER_NAME.match(text, m.end()) else None
            if named and SECRET_NAME.fullmatch(named) and re.fullmatch(r"[A-Za-z0-9/+=]{16,}", value):
                clean = self._masked("secret", value)
            else:
                clean = self.text(value)
            return raw if clean == value else json.dumps(clean, ensure_ascii=raw.isascii())

        return TOKEN.sub(token, text)

    def _plain(self, text: str) -> str:
        for kind, (rx, _) in REPLACE.items():
            def repl(m, kind=kind):
                return self._masked(kind, m.group(0))
            text = rx.sub(repl, text)
        for value, kind in self.known.items():
            if value in text:
                text = text.replace(value, self._placeholder(kind, value))
                self.counts[kind] += 1
        return text

    def file(self, path: Path) -> bool:
        try:
            original = path.read_text()
        except (UnicodeDecodeError, OSError):
            return False  # binary: not sanitized, listed by the caller
        cleaned = self.text(original)
        if cleaned != original:
            path.write_text(cleaned)
        return True

    def report(self) -> dict:
        return {"replacements": dict(sorted(self.counts.items())),
                "distinct_values": dict(sorted(Counter(k for k, _ in self.placeholders).items()))}


def main(argv=None) -> int:
    from tools.security import publication as P
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("paths", nargs="+", type=Path)
    ap.add_argument("--report", type=Path)
    args = ap.parse_args(argv)
    private = P.private_dir()
    for i, path in enumerate(args.paths):  # out of the published place before anything else can fail
        (private / str(i)).mkdir()
        if path.exists() or path.is_symlink():
            shutil.move(path, private / str(i) / path.name)
    known, kept = P.live_values(), 0
    try:
        stage, report = P.clean_copy([private], known)
    except P.Withheld as exc:
        for i, path in enumerate(args.paths):
            records = P.job_records([private / str(i) / path.name], known)
            kept += len(records)
            P.withhold(path, str(exc), records)
        print(f"::warning::withheld, not published: {exc}")
        print(f"the originals are in {private}", file=sys.stderr)
        return 0 if kept else 1
    for i, path in enumerate(args.paths):
        if (stage / str(i) / path.name).exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(stage / str(i) / path.name, path)
    shutil.rmtree(stage)
    shutil.rmtree(private)
    if args.report:
        args.report.write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report))
    return 0


if __name__ == "__main__":
    sys.exit(main())
