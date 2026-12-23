"""The barrier in front of everything a workflow publishes (D-117): fail closed.

Records are made in a private directory. `publish()` copies them, sanitizes the copy, checks it, and only
then puts it in the published directory. If a step fails, or the process is killed, the published directory
never holds an unchecked file: only a notice, WITHHELD.json, with kinds and file names and no value.

The check does not trust the sanitizer. A copy is refused if:

- a file is binary, a link or a special file: nothing here can say what it holds;
- a pattern of the repository check still matches, or a second pass would change something;
- a value this process knows is there: its account and its credentials, also in base64, hexadecimal or
  URL encoding;
- a JSON, JSON lines, CSV or XML (SVG) file that was well formed is not any more, or a CSV lost its shape;
- a file listed in a SHA256SUMS of the copy does not match it any more;
- a file name holds a sensitive value.

It never stops a cleanup. The records a later destroy, cleanup or audit job needs (JOB_RECORDS) survive a
refusal, because they are accepted by their exact fields and forms, which have no room for anything else;
and the caller decides what a refusal means (tools/lifecycle/campaign.py).
Standard library only.
"""

from __future__ import annotations

import base64
import csv
import hashlib
import io
import json
import os
import re
import shutil
import stat
import tempfile
import urllib.parse
import xml.etree.ElementTree as ET
from pathlib import Path

from tools.security.patterns import DETECT
from tools.security.sanitize import MARKUP, Sanitizer, is_json

NOTICE = "WITHHELD.json"
CREDENTIALS = {"AWS_ACCESS_KEY_ID": "access-key", "AWS_SECRET_ACCESS_KEY": "secret", "AWS_SESSION_TOKEN": "token"}
ACCOUNTS = ("PDR_ROLE_ARN", "PDR_ACCOUNT_ID", "ACCOUNT")


DEPLOYMENT = r"[a-z0-9][a-z0-9-]{2,62}"
TIME = r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9:.]{8,15}(?:Z|[+-][0-9]{2}:[0-9]{2})"
JOB_RECORDS = {  # file name: {field: form}
    "deployment.json": {"deployment_id": DEPLOYMENT, "apply_started": bool, "lease_valid_until": TIME},
    "handoff.json": {"deployment_id": DEPLOYMENT, "generated_at": TIME, "eligible_count": int,
                     "hashes": ["[0-9a-f]{64}"], "check": "[0-9a-f]{64}"},
    "ownership.json": {"deployment_id": DEPLOYMENT, "owner_id": "[0-9a-f]{32}", "generation": int},
}


class Withheld(Exception):
    """Nothing was published. The message has kinds and file names, never a value."""


def private_dir(prefix: str = "pdr-private-") -> Path:
    """A new directory only this user reads, outside every published path."""
    base = os.environ.get("RUNNER_TEMP") or None
    return Path(tempfile.mkdtemp(prefix=prefix, dir=base))


def live_values(env=os.environ) -> dict[str, str]:
    """{value: kind} of what this process holds: found wherever it is, not only where a pattern expects it."""
    out = {v: kind for name, kind in CREDENTIALS.items() if len(v := env.get(name, "")) >= 16}
    for name in ACCOUNTS:
        out.update({a: "account" for a in re.findall(r"(?<![0-9])[0-9]{12}(?![0-9])", env.get(name, ""))})
    return out


def encodings(value: str) -> set[bytes]:
    """The forms a value takes inside encoded text. Base64 depends on the position: three variants, without
    the characters that also hold bits of the neighbours."""
    raw = value.encode()
    forms = {raw, raw.hex().encode(), raw.hex().upper().encode(), urllib.parse.quote(value, safe="").encode()}
    for shift in range(3):
        text = base64.b64encode(b"\0" * shift + raw)
        forms.add(text[(0, 2, 3)[shift]:len(text) // 4 * 4 - 4])
    return {f for f in forms if len(f) >= 12}


def shape(name: str, text: str):
    """What must survive the sanitizer; None when the file was not well formed to begin with."""
    suffix = Path(name).suffix.lower()
    try:
        if suffix == ".json":
            json.loads(text)
            return "json"
        if suffix in (".jsonl", ".ndjson"):
            return [is_json(line) for line in text.splitlines()]
        if suffix == ".csv":
            return [len(row) for row in csv.reader(io.StringIO(text), strict=True)]
        if suffix in (".svg", ".xml"):
            return [e.tag for e in ET.fromstring(text).iter()]
    except (ValueError, csv.Error, ET.ParseError, RecursionError):
        return None
    return None


def read_text(path: Path) -> str | None:
    if not stat.S_ISREG(path.lstat().st_mode):
        return None
    try:
        text = path.read_bytes().decode("utf-8")
    except UnicodeDecodeError:
        return None
    return None if "\0" in text else text


def _has_form(value, form) -> bool:
    if isinstance(form, list):
        return isinstance(value, list) and all(_has_form(v, form[0]) for v in value)
    if isinstance(form, str):
        return isinstance(value, str) and re.fullmatch(form, value) is not None
    return type(value) is form and (form is bool or 0 <= value < 10**6)


def is_job_record(name: str, text: str | None, known: dict[str, str]) -> bool:
    """Exactly the fields and forms of JOB_RECORDS, and none of the values this process knows."""
    forms = JOB_RECORDS.get(Path(name).name)
    if forms is None or text is None or any(v in text for v in known):
        return False
    try:
        doc = json.loads(text)
    except (ValueError, RecursionError):
        return False
    return isinstance(doc, dict) and "deployment_id" in doc and all(
        k in forms and _has_form(v, forms[k]) for k, v in doc.items()) and text.count('"deployment_id"') == 1


def job_records(sources: list[Path], known: dict[str, str]) -> dict[str, str]:
    found = {}
    for src in sources:
        for p in sorted(x for name in JOB_RECORDS for x in src.rglob(name)):
            text = read_text(p)
            if is_job_record(p.name, text, known) and not problems_of("", name := p.relative_to(src).as_posix(), known):
                found[name] = text
    return found


def problems_of(name: str, text: str, known: dict[str, str]) -> list[str]:
    """What is still in a sanitized text. Kinds only."""
    found = [f"{name}: {label}" for label, rx in DETECT.items() if any(rx.search(line) for line in text.splitlines())]
    again = Sanitizer(known)
    if again.text(text, markup=Path(name).suffix.lower() in MARKUP) != text:
        found.append(f"{name}: a second pass would still replace {', '.join(sorted(again.counts))}")
    data = text.encode()
    found += [f"{name}: a known {kind} is still there, as it is or encoded" for value, kind in known.items()
              if any(form in data for form in encodings(value))]
    return found


def sealed_problems(root: Path) -> list[str]:
    """A package that carries its own checksums is published as it was sealed, or not at all."""
    found = []
    for sums in sorted(root.rglob("SHA256SUMS")):
        for line in sums.read_text().splitlines():
            digest, _, name = line.partition("  ")
            p = sums.parent / name
            if not p.is_file() or hashlib.sha256(p.read_bytes()).hexdigest() != digest:
                found.append(f"{sums.relative_to(root).as_posix()}: a listed file does not match it")
                break
    return found


def clean_copy(sources: list[Path], known: dict[str, str]) -> tuple[Path, dict]:
    """A private directory with the sanitized, checked copy of the sources (later ones win), and the
    sanitizer's report. Raises Withheld, and leaves no copy."""
    stage = private_dir()
    try:
        for src in sources:
            shutil.copytree(src, stage, dirs_exist_ok=True, symlinks=True)
        s, problems = Sanitizer(known), []
        sealed = not sealed_problems(stage)
        for p in sorted(x for x in stage.rglob("*") if x.is_symlink() or not x.is_dir()):
            name = p.relative_to(stage).as_posix()
            if problems_of("", name, known):
                problems.append("a file name holds a sensitive value")
                continue
            text = read_text(p)
            if text is None:
                problems.append(f"{name}: not a text file")
                continue
            if is_job_record(name, text, known):
                continue
            clean = s.text(text, markup=p.suffix.lower() in MARKUP)
            before = shape(name, text)
            if before is not None and shape(name, clean) != before:
                problems.append(f"{name}: no longer well formed")
            problems += problems_of(name, clean, known)
            if clean != text:
                p.write_text(clean, encoding="utf-8", newline="")
        if sealed:
            problems += sealed_problems(stage)
        if problems:
            raise Withheld("; ".join(sorted(set(problems))[:20]))
        return stage, s.report()
    except Withheld:
        shutil.rmtree(stage, ignore_errors=True)
        raise
    except Exception as exc:  # noqa: BLE001  whatever failed, nothing is published
        shutil.rmtree(stage, ignore_errors=True)
        raise Withheld(f"the sanitizer or its check failed: {type(exc).__name__}") from None


def publish(src: Path, dest: Path, known: dict[str, str] | None = None) -> dict:
    """The checked copy of `src`, with what `dest` already held, becomes `dest`. When refused, `dest` holds
    only the job records and the notice, and Withheld is raised."""
    known = live_values() if known is None else known
    sources = [d for d in (dest, src) if d.is_dir()]
    try:
        stage, report = clean_copy(sources, known)
    except Withheld as exc:
        withhold(dest, str(exc), job_records(sources, known))
        raise
    try:
        for p in sorted(x for x in stage.rglob("*") if x.is_file()):
            to = dest / p.relative_to(stage)
            to.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(p, to)
        (dest / NOTICE).unlink(missing_ok=True)
    finally:
        shutil.rmtree(stage, ignore_errors=True)
    return report


def withhold(dest: Path, why: str, records: dict[str, str] | None = None) -> None:
    """`dest` becomes the notice and the job records, nothing else."""
    if dest.is_dir() and not dest.is_symlink():
        shutil.rmtree(dest)
    else:
        dest.unlink(missing_ok=True)
    dest.mkdir(parents=True)
    for name, text in (records or {}).items():
        (dest / name).parent.mkdir(parents=True, exist_ok=True)
        (dest / name).write_text(text)
    (dest / NOTICE).write_text(json.dumps({"withheld": True, "problems": why.split("; ")}, indent=2) + "\n")
