"""The SMART client keys as Secrets Manager secrets (A-58, D-68): the writer's post-step and the
registration edits of a key rotation.

  python -m pdr_adapters.smart_keys store --root data/fhir_auth
      After upstream's fhir/auth/clients.py, in the writer family (smart-clients): every key file
      named by infra/smart-keys.json is stored in its secret (ARNs from PDR_SMART_SECRETS, a JSON
      object of secret name to ARN, set by the task definition). The version's request token is
      derived from the public keys, so storing the same keys again makes no new version.
  python -m pdr_adapters.smart_keys stage --secret NAME --root data/fhir_auth
  python -m pdr_adapters.smart_keys promote --secret NAME --version VERSION_ID
      A planned rotation of one key (docs/15, section 10): the new key stored as AWSPENDING (the
      running tasks and new ones still receive AWSCURRENT), then made AWSCURRENT once its public
      key is registered; the API task replaced after that receives it.
  python -m pdr_adapters.smart_keys register-key --clients FILE --client ID --pem-file PEM
  python -m pdr_adapters.smart_keys retire-key --clients FILE --client ID --thumbprint T
      Add a second public key to a client's registration (upstream's server accepts an assertion
      signed by any key of the client's jwks), or remove one; the file is replaced atomically and
      upstream's authorization server imports it when its mtime changes.

Nothing read from a key is printed: only secret names, counts and RFC 7638 thumbprints.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import uuid
from pathlib import Path

from pdr_adapters import key_init

HERE = Path(__file__).resolve().parent
SPEC_CANDIDATES = (HERE.parents[1] / "infra" / "smart-keys.json", HERE.parent / "smart-keys.json")
TOKEN_NAMESPACE = uuid.UUID("5f2b8f62-7d0a-4c1e-9b2a-58a58a58a058")


def load_spec(path: str | None = None) -> dict:
    candidates = [Path(path)] if path else [Path(p) for p in filter(None, [os.environ.get("PDR_SMART_SPEC")])]
    for p in candidates or SPEC_CANDIDATES:
        if p.is_file():
            return json.loads(p.read_text())
    raise FileNotFoundError("infra/smart-keys.json not found (PDR_SMART_SPEC)")


def family_of(step: str, spec: dict | None = None) -> str | None:
    """The key family a step runs in, or None if the step reads no client key."""
    spec = spec or load_spec()
    found = [f for f, d in spec["families"].items() if step in d["steps"]]
    return found[0] if found else None


def secret_values(root: Path, spec: dict) -> dict[str, tuple[str, list[str]]]:
    """Secret name -> (value to store, thumbprints) for the key files present under root."""
    out = {}
    for name, s in spec["secrets"].items():
        if "file" in s:
            path = root / s["file"]
            if path.is_file():
                pem = path.read_text()
                out[name] = (pem, [key_init.thumbprint(key_init.check_pem(name, pem))])
        else:
            pattern = re.compile(s["pattern"])
            files = sorted(p for p in (root / s["bundle"]).glob("*.pem") if pattern.fullmatch(p.stem))
            if not files:
                continue
            bundle = {p.stem: p.read_text() for p in files}
            keys = {c: key_init.check_pem(f"{name}[{c}]", pem) for c, pem in bundle.items()}
            value = json.dumps({c: key_init.compact(k) for c, k in keys.items()}, sort_keys=True, separators=(",", ":"))
            if len(value.encode()) > key_init.MAX_SECRET_BYTES:
                raise ValueError(f"{name}: {len(files)} keys exceed a secret's {key_init.MAX_SECRET_BYTES} bytes")
            out[name] = (value, [key_init.thumbprint(k) for _, k in sorted(keys.items())])
    return out


def request_token(name: str, thumbprints: list[str]) -> str:
    return str(uuid.uuid5(TOKEN_NAMESPACE, name + ":" + ",".join(thumbprints)))


def store(root: Path, arns: dict[str, str], spec: dict | None = None, client=None) -> list[dict]:
    spec = spec or load_spec()
    unknown = set(arns) - set(spec["secrets"])
    if unknown:
        raise ValueError(f"PDR_SMART_SECRETS names unknown secrets: {sorted(unknown)}")
    values = secret_values(root, spec)
    missing = sorted(set(values) - set(arns))
    if missing:
        raise ValueError(f"no secret ARN for {missing} (PDR_SMART_SECRETS)")
    if client is None:
        import boto3

        client = boto3.client("secretsmanager")
    report = []
    for name, (value, prints) in sorted(values.items()):
        resp = client.put_secret_value(SecretId=arns[name], SecretString=value,
                                       ClientRequestToken=request_token(name, prints))
        report.append({"secret": name, "keys": len(prints), "version": resp.get("VersionId"),
                       "thumbprints": prints if len(prints) <= 3 else f"{len(prints)} keys"})
    return report


def stage(root: Path, name: str, arns: dict[str, str], spec: dict | None = None, client=None) -> dict:
    """The key file of one secret stored as a new AWSPENDING version (not yet delivered to tasks)."""
    spec = spec or load_spec()
    values = secret_values(root, spec)
    if name not in values or name not in arns:
        raise ValueError(f"{name}: no key file under {root} or no ARN in PDR_SMART_SECRETS")
    value, prints = values[name]
    if client is None:
        import boto3

        client = boto3.client("secretsmanager")
    resp = client.put_secret_value(SecretId=arns[name], SecretString=value, VersionStages=["AWSPENDING"],
                                   ClientRequestToken=request_token(name, prints))
    return {"secret": name, "version": resp["VersionId"], "stage": "AWSPENDING", "thumbprints": prints}


def promote(name: str, version: str, arns: dict[str, str], client=None) -> dict:
    """AWSCURRENT moved to version (ECS injects AWSCURRENT into the tasks started after this)."""
    if client is None:
        import boto3

        client = boto3.client("secretsmanager")
    stages = client.describe_secret(SecretId=arns[name]).get("VersionIdsToStages", {})
    if version not in stages:
        raise ValueError(f"{name}: no version {version}")
    current = next((v for v, st in stages.items() if "AWSCURRENT" in st), None)
    if current != version:
        extra = {"RemoveFromVersionId": current} if current else {}
        client.update_secret_version_stage(SecretId=arns[name], VersionStage="AWSCURRENT",
                                           MoveToVersionId=version, **extra)
    return {"secret": name, "current": version, "previous": current}


def public_jwk(client_id: str, pem: str) -> dict:
    """The registration's public key, in upstream's form (fhir/auth/clients.py public_jwk)."""
    numbers = key_init.check_pem(client_id, pem).public_key().public_numbers()
    return {"kty": "EC", "crv": "P-384", "x": key_init._b64(numbers.x, 48), "y": key_init._b64(numbers.y, 48),
            "kid": client_id, "alg": "ES384", "use": "sig"}


def jwk_thumbprint(jwk: dict) -> str:
    import base64
    import hashlib

    core = {k: jwk[k] for k in ("crv", "kty", "x", "y")}
    digest = hashlib.sha256(json.dumps(core, separators=(",", ":"), sort_keys=True).encode()).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode()


def _edit(clients: Path, client_id: str, change) -> list[str]:
    doc = json.loads(clients.read_text())
    entry = next((c for c in doc["clients"] if c["client_id"] == client_id), None)
    if entry is None or "jwks" not in entry:
        raise ValueError(f"{client_id}: no backend client of that id in {clients}")
    entry["jwks"]["keys"] = change(entry["jwks"]["keys"])
    if not entry["jwks"]["keys"]:
        raise ValueError(f"{client_id}: a client keeps at least one key")
    tmp = clients.with_suffix(".tmp")
    tmp.write_text(json.dumps(doc, indent=1))
    tmp.replace(clients)
    return [jwk_thumbprint(k) for k in entry["jwks"]["keys"]]


def register_key(clients: Path, client_id: str, pem: str) -> list[str]:
    new = public_jwk(client_id, pem)
    return _edit(clients, client_id, lambda keys: keys + [new] if jwk_thumbprint(new) not in
                 {jwk_thumbprint(k) for k in keys} else keys)


def retire_key(clients: Path, client_id: str, thumb: str) -> list[str]:
    return _edit(clients, client_id, lambda keys: [k for k in keys if jwk_thumbprint(k) != thumb])


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("store")
    s.add_argument("--root", type=Path, default=Path("data/fhir_auth"))
    g = sub.add_parser("stage")
    g.add_argument("--secret", required=True)
    g.add_argument("--root", type=Path, default=Path("data/fhir_auth"))
    m = sub.add_parser("promote")
    m.add_argument("--secret", required=True)
    m.add_argument("--version", required=True)
    r = sub.add_parser("register-key")
    r.add_argument("--clients", type=Path, required=True)
    r.add_argument("--client", required=True)
    r.add_argument("--pem-file", type=Path, required=True)
    t = sub.add_parser("retire-key")
    t.add_argument("--clients", type=Path, required=True)
    t.add_argument("--client", required=True)
    t.add_argument("--thumbprint", required=True)
    args = ap.parse_args(argv)
    try:
        arns = json.loads(os.environ.get("PDR_SMART_SECRETS") or "{}")
        if args.cmd in ("store", "stage", "promote") and not arns:
            raise ValueError("PDR_SMART_SECRETS is not set (secret name -> ARN)")
        if args.cmd == "stage":
            print(json.dumps({"smart_keys": "staged", **stage(args.root, args.secret, arns)}, sort_keys=True))
        elif args.cmd == "promote":
            print(json.dumps({"smart_keys": "promoted", **promote(args.secret, args.version, arns)}, sort_keys=True))
        elif args.cmd == "store":
            for line in store(args.root, arns):
                print(json.dumps({"smart_keys": "stored", **line}, sort_keys=True))
        elif args.cmd == "register-key":
            print(json.dumps({"smart_keys": "registered", "client": args.client,
                              "keys": register_key(args.clients, args.client, args.pem_file.read_text())}))
        else:
            print(json.dumps({"smart_keys": "retired", "client": args.client,
                              "keys": retire_key(args.clients, args.client, args.thumbprint)}))
    except (ValueError, key_init.KeyError_, FileNotFoundError) as exc:
        print(f"smart_keys: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
