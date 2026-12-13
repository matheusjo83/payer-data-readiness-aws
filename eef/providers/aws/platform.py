"""The platform.aws extension, validated by the provider (ADR 0013).

Kit 1.0.0 loads platform schemas only from its shared eef/contracts/platform/, and its check K9
refuses any file added there. The AWS schema therefore lives in this package, and AWS documents
are validated in two parts: the kit's own validator (core contract, semantic rules, kit platform
schemas), then this schema on platform.aws. The kit's aws v0.1 placeholder accepts any object, so
nothing the kit checks is lost. Proposed to the source repository as a kit change (0.8-41)."""

from __future__ import annotations

from pathlib import Path

from eef.core import contract
from eef.core.schema import Schema

SCHEMA_PATH = Path(__file__).resolve().parent / "contracts/platform/aws-v1.schema.json"
SCHEMA_ID = "pdr.cec.platform.aws/1.0"


def schema() -> Schema:
    return Schema.load(SCHEMA_PATH)


def platform_errors(doc: dict) -> list[str]:
    ext = (doc.get("platform") or {}).get("aws")
    if ext is None:
        return ["$.platform.aws: missing (AWS documents carry the AWS collection profile records)"]
    return [e.replace("$", "$.platform.aws", 1) for e in schema().errors(ext)]


def validate(doc: dict) -> list[str]:
    """Kit validation first; the AWS extension only on a document the kit accepts."""
    errs = contract.validate(doc)
    return errs or platform_errors(doc)
