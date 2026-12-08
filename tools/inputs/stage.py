#!/usr/bin/env python3
"""Stage every external input of the pinned upstream into a directory that mirrors the input bucket
(0.3-02, ADR 0004): download, verify, record.

    python tools/inputs/stage.py [--dir .inputs] [--upstream .upstream] [--update-lock] [--only KIND ...]

What upstream v3.5.0 downloads, read from upstream's own source (one source of truth):

  synthea      tools/synthea-with-dependencies-<v>.jar     scripts/generate_synthea.sh (SHA-256 pinned upstream)
  validator    tools/validator_cli-<v>.jar                 fhir/validate.py (version pinned upstream)
  icd10cm      data/terminology/icd10cm_fy<year>.zip       ingestion/load_terminology.py (SHA-256 pinned upstream)
  ndc          data/terminology/ndctext.zip (+ .modified)  ingestion/load_terminology.py (current weekly file)
  sof-tests    data/sof_tests/*.json from a tarball        fhir/conformance.py (commit pinned upstream)
  fhir-packages ~/.fhir/packages/<id>#<version>            fhir/validate.py IGs and their dependencies

Verification: an upstream SHA-256 pin must match; otherwise the SHA-256 must match inputs.lock.json
(written by --update-lock, reviewed like code). The NDC file changes weekly: it is never locked,
only recorded with its Last-Modified date (one snapshot per campaign). The directory gets a
manifest.json describing every file: what `pdr-step` checks before using an input.

Standard library only. Network: the public download sites upstream itself uses; no AWS call.
"""

from __future__ import annotations

import argparse
import ast
import hashlib
import io
import json
import re
import sys
import tarfile
import time
import urllib.error
import urllib.request
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
LOCK = ROOT / "tools" / "inputs" / "inputs.lock.json"
REGISTRY = "https://packages.fhir.org"
# Some packages (us.nlm.vsac) are only on the secondary registry.
REGISTRIES = (REGISTRY, "https://packages2.fhir.org/packages")
# cms.gov rejects requests without a browser-like User-Agent (as upstream's loader notes).
HEADERS = {"User-Agent": "Mozilla/5.0 (payer-data-readiness-aws input staging)"}


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


# Rate limits and gateway errors are retried a bounded number of times (HTTP 429 from a public
# host failed the regression's input staging on 2026-12-08); every input is still verified.
RETRY_STATUS = (429, 502, 503, 504)
RETRIES, MAX_WAIT = 5, 120


def retry_wait(exc: urllib.error.HTTPError, attempt: int) -> float:
    after = (exc.headers or {}).get("Retry-After", "")
    wait = float(after) if after.strip().isdigit() else 10.0 * 2 ** attempt
    return min(wait, MAX_WAIT)


def fetch(url: str, sleep=time.sleep) -> tuple[bytes, str | None]:
    for attempt in range(RETRIES + 1):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=HEADERS), timeout=600) as r:
                return r.read(), r.headers.get("Last-Modified")
        except urllib.error.HTTPError as exc:
            if exc.code not in RETRY_STATUS or attempt == RETRIES:
                raise
            wait = retry_wait(exc, attempt)
            print(f"  HTTP {exc.code} from {url}: retry {attempt + 1}/{RETRIES} in {wait:.0f} s", flush=True)
            sleep(wait)
    raise AssertionError("unreachable")


# --- What upstream pins ---------------------------------------------------------------------

def literal(node: ast.AST, env: dict):
    """Evaluate literals, names already known, string/number +, f-strings, tuples, lists and dicts.
    Anything else raises ValueError: upstream's code is read, never run."""
    if isinstance(node, ast.Constant):
        return node.value
    if isinstance(node, ast.Name) and node.id in env:
        return env[node.id]
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        return literal(node.left, env) + literal(node.right, env)
    if isinstance(node, ast.JoinedStr):
        return "".join(str(literal(v.value if isinstance(v, ast.FormattedValue) else v, env)) for v in node.values)
    if isinstance(node, (ast.Tuple, ast.List)):
        items = [literal(e, env) for e in node.elts]
        return tuple(items) if isinstance(node, ast.Tuple) else items
    if isinstance(node, ast.Dict):
        return {literal(k, env): literal(v, env) for k, v in zip(node.keys, node.values)}
    raise ValueError(type(node).__name__)


def module_constants(path: Path, names: set[str]) -> dict:
    """Literal top-level assignments of a Python file, evaluated without running it."""
    env: dict = {}
    for node in ast.parse(path.read_text()).body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            try:
                env[node.targets[0].id] = literal(node.value, env)
            except (ValueError, TypeError, KeyError):
                continue  # not a literal: not an input
    return {k: env[k] for k in names if k in env}


def upstream_inputs(up: Path) -> list[dict]:
    """The input list, from upstream's source."""
    out = []
    sh = (up / "scripts" / "generate_synthea.sh").read_text()
    version = re.search(r'SYNTHEA_VERSION="\$\{SYNTHEA_VERSION:-([^}]+)\}"', sh).group(1)
    pin = re.search(r'SYNTHEA_SHA256="\$\{SYNTHEA_SHA256-([0-9a-f]{64})\}"', sh).group(1)
    out.append({"kind": "synthea", "key": f"synthea/synthea-with-dependencies-{version}.jar",
                "url": f"https://github.com/synthetichealth/synthea/releases/download/{version}/synthea-with-dependencies.jar",
                "target": f"tools/synthea-with-dependencies-{version}.jar", "upstream_sha256": pin})

    v = module_constants(up / "fhir" / "validate.py", {"VALIDATOR_VERSION", "VALIDATOR_URL"})
    out.append({"kind": "validator", "key": f"validator/validator_cli-{v['VALIDATOR_VERSION']}.jar",
                "url": v["VALIDATOR_URL"], "target": f"tools/validator_cli-{v['VALIDATOR_VERSION']}.jar"})

    t = module_constants(up / "ingestion" / "load_terminology.py", {"CMS", "ICD10CM_RELEASES", "NDC_URL"})
    for fy, (url, digest) in sorted(t["ICD10CM_RELEASES"].items()):
        out.append({"kind": "icd10cm", "key": f"terminology/icd10cm_fy{fy}.zip", "url": url,
                    "target": f"data/terminology/icd10cm_fy{fy}.zip", "upstream_sha256": digest})
    out.append({"kind": "ndc", "key": "terminology/ndctext.zip", "url": t["NDC_URL"],
                "target": "data/terminology/ndctext.zip", "lock": False})

    c = module_constants(up / "fhir" / "conformance.py", {"SUITE_REPO", "SUITE_COMMIT"})
    out.append({"kind": "sof-tests", "key": f"sof-tests/{c['SUITE_COMMIT']}.tar.gz",
                "url": f"https://codeload.github.com/{c['SUITE_REPO']}/tar.gz/{c['SUITE_COMMIT']}",
                "target": "data/sof_tests/", "extract": "sof-tests"})
    return out


def validator_packages(up: Path) -> list[str]:
    text = (up / "fhir" / "validate.py").read_text()
    return sorted(set(re.findall(r'"(hl7\.[a-z0-9.\-]+#[0-9][0-9A-Za-z.\-]*)"', text)))


def fetch_package(name: str, version: str) -> tuple[bytes, str] | None:
    for registry in REGISTRIES:
        try:
            return fetch(f"{registry}/{name}/{version}")[0], f"{registry}/{name}/{version}"
        except urllib.error.HTTPError as exc:
            if exc.code != 404:
                raise
    return None


def resolve_packages(roots: list[str], unresolved: list[str]) -> list[tuple[str, str, bytes, str]]:
    """Packages and their transitive dependencies from the FHIR package registries. A dependency
    no registry has is listed in `unresolved` (the validator resolves versions itself)."""
    seen: dict[str, tuple[str, str, bytes, str]] = {}
    todo = list(roots)
    tried: set[str] = set()
    while todo:
        ref = todo.pop()
        name, version = ref.split("#", 1)
        if ref in tried:
            continue
        tried.add(ref)
        got = fetch_package(name, version)
        if got is None:
            if ref in roots:
                raise SystemExit(f"FHIR package {ref} (named by upstream) not found in {REGISTRIES}")
            unresolved.append(ref)
            continue
        data, url = got
        with tarfile.open(fileobj=io.BytesIO(data)) as tar:
            meta = json.load(tar.extractfile("package/package.json"))
        seen[ref] = (name, version, data, url)
        for dep, dep_version in (meta.get("dependencies") or {}).items():
            if re.fullmatch(r"[0-9]+(\.[0-9]+)*(-[0-9A-Za-z.]+)?", dep_version):  # exact versions only
                todo.append(f"{dep}#{dep_version}")
            else:
                unresolved.append(f"{dep}#{dep_version} (not an exact version)")
    return sorted(seen.values(), key=lambda p: (p[0], p[1]))


# --- Staging ---------------------------------------------------------------------------------

def stage(dest: Path, up: Path, kinds: set[str] | None, update_lock: bool, refresh_ndc: bool = False) -> int:
    lock = json.loads(LOCK.read_text()) if LOCK.is_file() else {}
    manifest_path = dest / "manifest.json"
    manifest = json.loads(manifest_path.read_text()) if manifest_path.is_file() else {"files": {}}
    problems = []
    upstream_commit = (up / ".git").exists() and __import__("subprocess").run(
        ["git", "-C", str(up), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()

    items = upstream_inputs(up)
    for item in items:
        if kinds and item["kind"] not in kinds:
            continue
        stage_one(dest, item, lock, manifest, problems, update_lock, refresh=refresh_ndc)

    if not kinds or "fhir-packages" in kinds:
        unresolved: list[str] = []
        for name, version, data, url in resolve_packages(validator_packages(up), unresolved):
            item = {"kind": "fhir-packages", "key": f"fhir-packages/{name}#{version}.tgz",
                    "url": url, "target": f"~/.fhir/packages/{name}#{version}/", "extract": "fhir-package"}
            stage_one(dest, item, lock, manifest, problems, update_lock, data=data)
        manifest["fhir_packages_unresolved"] = sorted(set(unresolved))

    manifest.update({"schema_version": 1, "upstream_commit": upstream_commit or None,
                     "staged_at": datetime.now(UTC).isoformat(timespec="seconds")})
    dest.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n")
    if update_lock:
        LOCK.write_text(json.dumps(lock, indent=2, sort_keys=True) + "\n")
    for p in problems:
        print(f"MISMATCH: {p}", file=sys.stderr)
    print(f"{len(manifest['files'])} input(s) in {dest}; {len(problems)} mismatch(es)")
    return 1 if problems else 0


def stage_one(dest, item, lock, manifest, problems, update_lock, data: bytes | None = None,
              refresh: bool = False) -> None:
    path = dest / item["key"]
    modified = None
    if data is None:
        if path.is_file() and (item.get("lock", True) or not refresh):
            data = path.read_bytes()  # staged before: verified again below, not downloaded
        else:
            print(f"downloading {item['url']}")
            data, modified = fetch(item["url"])
    digest = sha256_bytes(data)
    expected = item.get("upstream_sha256") or (lock.get(item["key"]) if item.get("lock", True) else None)
    if expected and digest != expected:
        problems.append(f"{item['key']}: {digest} != {expected} "
                        f"({'upstream pin' if item.get('upstream_sha256') else 'inputs.lock.json'})")
        return
    if item.get("lock", True) and not item.get("upstream_sha256"):
        if expected is None and not update_lock:
            problems.append(f"{item['key']}: not in inputs.lock.json (run with --update-lock and review)")
            return
        lock[item["key"]] = digest
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    entry = {k: item[k] for k in ("kind", "url", "target", "extract") if k in item}
    entry.update(sha256=digest, bytes=len(data),
                 verified_by="upstream pin" if item.get("upstream_sha256")
                 else ("inputs.lock.json" if item.get("lock", True) else "recorded (changes weekly)"))
    if modified or (not item.get("lock", True) and item["key"] in manifest["files"]):
        entry["last_modified"] = modified or manifest["files"][item["key"]].get("last_modified")
    manifest["files"][item["key"]] = entry


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--dir", default=str(ROOT / ".inputs"))
    ap.add_argument("--upstream", default=str(ROOT / ".upstream"))
    ap.add_argument("--update-lock", action="store_true")
    ap.add_argument("--refresh-ndc", action="store_true", help="download the weekly NDC file again")
    ap.add_argument("--only", nargs="+", choices=["synthea", "validator", "icd10cm", "ndc", "sof-tests",
                                                  "fhir-packages"])
    args = ap.parse_args(argv)
    return stage(Path(args.dir), Path(args.upstream), set(args.only or []) or None, args.update_lock,
                 args.refresh_ndc)


if __name__ == "__main__":
    sys.exit(main())
