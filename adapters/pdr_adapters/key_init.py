"""Init container of a task that needs SMART client keys (A-58, D-68).

ECS injects each secret of the task's key set (infra/smart-keys.json) into this container only, as
an environment variable PDR_KEY_<NAME>; this program checks every value, writes the PEM files on
the task volume the task's other container mounts read-only, and exits. The task definition makes
that container depend on this one's success, so a missing or invalid key stops the task before
upstream's program starts.

  python -I key_init.py --root /run/pdr/fhir_auth \\
      --file PDR_KEY_GATEWAY_PATIENT_ACCESS=gateway/gateway-patient-access.pem \\
      --bundle PDR_KEY_PROVIDERS=keys --pattern '^provider-...$'

Every value is checked before any file is written. Nothing read from a secret is ever printed:
errors name the variable and the reason only; each written file is reported with the RFC 7638
thumbprint of its public key, which tells which key version a task received.

Files 0400 and directories 0500, owned by this container's user (the reading container runs as
the same user, 10001); the other container mounts the volume read-only. The writer family
(fhir-clients) has no init container: it makes new keys and only stores them (smart_keys.py).
Standard library and cryptography only: it runs in the API image and the pipeline image.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
import re
import sys
from pathlib import Path

MAX_SECRET_BYTES = 65536  # Secrets Manager's limit for a secret value
COMPACT = "p384:"  # a bundle's entry: this prefix and the private value, base64url
ENV_NAME = re.compile(r"^PDR_KEY_[A-Z0-9_]+$")
CONFIG, INVALID, IO_ERROR = 2, 3, 1


class KeyError_(Exception):
    """A missing or invalid value; the message never contains the value."""


def env_name(secret: str) -> str:
    return "PDR_KEY_" + re.sub(r"[^A-Za-z0-9]", "_", secret).upper()


def _b64(n: int, size: int) -> str:
    return base64.urlsafe_b64encode(n.to_bytes(size, "big")).rstrip(b"=").decode()


def check_pem(name: str, value: str):
    """The private key in value (ES384: an EC P-384 key, as upstream's clients.py makes), or an error."""
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ec

    if "-----BEGIN" not in value or value.count("-----BEGIN") != 1:
        raise KeyError_(f"{name}: not one PEM private key")
    try:
        key = serialization.load_pem_private_key(value.encode(), password=None)
    except Exception:  # noqa: BLE001 - the library's message may quote the input: never shown
        raise KeyError_(f"{name}: not a PEM private key (or encrypted)") from None
    if not isinstance(key, ec.EllipticCurvePrivateKey) or key.curve.name != "secp384r1":
        raise KeyError_(f"{name}: not an EC P-384 key (upstream signs client assertions with ES384)")
    return key


def compact(key) -> str:
    """The private value of a P-384 key alone, 64 characters: a bundle of PEM files (300 providers at
    1x, about 100 KB) does not fit a secret (64 KiB); the public key follows from the private value."""
    return COMPACT + _b64(key.private_numbers().private_value, 48)


def expand(name: str, value: str) -> str:
    """The PEM of a bundle's entry, in the form upstream's clients.py writes (PKCS#8, unencrypted)."""
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ec

    if not value.startswith(COMPACT):
        return value  # already a PEM: checked by check_pem
    try:
        raw = base64.b64decode(value[len(COMPACT):], altchars=b"-_", validate=True)
        if len(raw) != 48:
            raise ValueError
        key = ec.derive_private_key(int.from_bytes(raw, "big"), ec.SECP384R1())
    except ValueError:
        raise KeyError_(f"{name}: not a P-384 private value") from None
    return key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                             serialization.NoEncryption()).decode()


def thumbprint(key) -> str:
    """RFC 7638 thumbprint of the public key (EC): public, safe to log."""
    numbers = key.public_key().public_numbers()
    jwk = {"crv": "P-384", "kty": "EC", "x": _b64(numbers.x, 48), "y": _b64(numbers.y, 48)}
    digest = hashlib.sha256(json.dumps(jwk, separators=(",", ":"), sort_keys=True).encode()).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode()


def safe_relative(rel: str) -> Path:
    path = Path(rel)
    if path.is_absolute() or ".." in path.parts or not path.parts:
        raise KeyError_(f"{rel!r}: a path relative to --root without '..'")
    return path


def read_env(name: str) -> str:
    if not ENV_NAME.match(name):
        raise KeyError_(f"{name}: variable names must match {ENV_NAME.pattern}")
    value = os.environ.get(name)
    if value is None or not value.strip():
        raise KeyError_(f"{name}: not set (the task definition must inject the secret into this container)")
    if len(value.encode()) > MAX_SECRET_BYTES:
        raise KeyError_(f"{name}: larger than a secret can be")
    return value


def plan(args) -> list[tuple[str, Path, str, str]]:
    """Every file to write: (variable, relative path, PEM, thumbprint); raises before any write."""
    files = []
    for spec in args.file:
        name, _, rel = spec.partition("=")
        value = read_env(name)
        files.append((name, safe_relative(rel), value, thumbprint(check_pem(name, value))))
    for spec in args.bundle:
        name, _, rel = spec.partition("=")
        value = read_env(name)
        if not args.pattern:
            raise KeyError_("--bundle needs --pattern (the client ids it may hold)")
        try:
            bundle = json.loads(value)
        except ValueError:
            raise KeyError_(f"{name}: not a JSON object of client id to key") from None
        if not isinstance(bundle, dict) or not bundle:
            raise KeyError_(f"{name}: not a non-empty JSON object of client id to key")
        pattern = re.compile(args.pattern)
        for client, pem in sorted(bundle.items()):
            if not isinstance(client, str) or not pattern.fullmatch(client):
                raise KeyError_(f"{name}: a client id does not match {args.pattern}")
            if not isinstance(pem, str):
                raise KeyError_(f"{name}[{client}]: not a string")
            label = f"{name}[{client}]"
            pem = expand(label, pem)
            files.append((label, safe_relative(rel) / f"{client}.pem", pem, thumbprint(check_pem(label, pem))))
    targets = [f[1] for f in files]
    if len(set(targets)) != len(targets):
        raise KeyError_("two keys would be written to the same file")
    return files


def write_atomic(path: Path, data: str, mode: int) -> None:
    tmp = path.with_name(f".{path.name}.tmp")
    tmp.unlink(missing_ok=True)
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0), mode)
    try:
        os.write(fd, data.encode())
        os.fsync(fd)
    finally:
        os.close(fd)
    os.chmod(tmp, mode)
    os.replace(tmp, path)


def materialize(root: Path, files) -> list[dict]:
    file_mode, dir_mode = 0o400, 0o500
    if root.is_symlink():
        raise KeyError_(f"{root}: a symbolic link")
    dirs: set[Path] = set()
    for _, rel, pem, _ in files:
        target = root / rel
        for parent in reversed(target.relative_to(root).parents[:-1]):
            d = root / parent
            if d.is_symlink():
                raise KeyError_(f"{d}: a symbolic link")
            d.mkdir(mode=0o700, exist_ok=True)
            os.chmod(d, 0o700)  # writable while writing
            dirs.add(d)
        write_atomic(target, pem, file_mode)
    for d in sorted(dirs, key=lambda p: len(p.parts), reverse=True):
        os.chmod(d, dir_mode)
    return [{"key_init": name, "file": str(rel), "mode": oct(file_mode), "thumbprint": tp}
            for name, rel, _, tp in files]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--root", required=True, type=Path, help="the task volume's mount point")
    ap.add_argument("--file", action="append", default=[], metavar="ENV=RELPATH")
    ap.add_argument("--bundle", action="append", default=[], metavar="ENV=RELDIR")
    ap.add_argument("--pattern", help="client ids a bundle may hold (a regular expression)")
    args = ap.parse_args(argv)
    if not args.file and not args.bundle:
        print("key_init: no --file or --bundle: nothing to do is a configuration error", file=sys.stderr)
        return CONFIG
    try:
        files = plan(args)
        written = materialize(args.root, files)
    except KeyError_ as exc:
        print(f"key_init: {exc}; no key written, the task must not start", file=sys.stderr)
        return INVALID
    except OSError as exc:
        print(f"key_init: {type(exc).__name__} on {exc.filename}; the task must not start", file=sys.stderr)
        return IO_ERROR
    for line in written:
        print(json.dumps(line, sort_keys=True))
    print(json.dumps({"key_init": "done", "files": len(written)}, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
