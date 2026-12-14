"""A small, offline IAM policy evaluator for the matrix tests (ADR 0014 D2). Standard library only.

It evaluates identity policies the way IAM documents it for one account: an explicit Deny in any
policy wins; otherwise an Allow whose action, resource and conditions all match; otherwise an
implicit deny. It covers what the project's policies use (Action/NotAction, Resource/NotResource,
the string, ARN, Null and Bool operators, IfExists, ForAnyValue/ForAllValues, and policy variables
`${key}` or `${key, 'default'}` in condition values (ADR 0015)). Anything else raises, so a new
construct cannot be skipped silently.

It is not IAM: it knows nothing of service control policies, resource policies, session policies,
service-side checks (a call AWS makes on the caller's behalf) or which context keys a service
really sends. Those limits are why the matrix is followed by an authenticated read-only
validation (ADR 0014, docs/evidence/v0.8.0/rc2-implementation.md).
"""

from __future__ import annotations

import re
from dataclasses import dataclass

ALLOW, EXPLICIT_DENY, IMPLICIT_DENY = "allow", "explicit-deny", "implicit-deny"

_STRING_OPS = {"StringEquals", "StringNotEquals", "StringEqualsIgnoreCase", "StringNotEqualsIgnoreCase",
               "StringLike", "StringNotLike", "ArnEquals", "ArnNotEquals", "ArnLike", "ArnNotLike", "Bool"}
_NEGATED = {"StringNotEquals", "StringNotEqualsIgnoreCase", "StringNotLike", "ArnNotEquals", "ArnNotLike"}


def _list(v) -> list:
    return v if isinstance(v, list) else [v]


def _glob(pattern: str, value: str, case: bool = True) -> bool:
    # IAM wildcards: * any run, ? one character; nothing else is special.
    rx = "".join(".*" if c == "*" else "." if c == "?" else re.escape(c) for c in pattern)
    return re.fullmatch(rx, value, 0 if case else re.IGNORECASE) is not None


def action_matches(pattern: str, action: str) -> bool:
    return _glob(pattern, action, case=False)


def resource_matches(pattern: str, arn: str) -> bool:
    return pattern == "*" or _glob(pattern, arn)


_VARIABLE = re.compile(r"\$\{([^},]+?)(?:,\s*'([^']*)')?\}")


def resolve(policy_value: str, ctx: dict) -> str | None:
    """Replace policy variables with request-context values. A variable without a value takes its
    default; without a default it matches nothing (None), which the simulator agrees with for the
    project's negated comparisons (docs/evidence/v0.8.0/adr-0015-iam-simulation.md, 7c)."""
    missing = False

    def sub(m: re.Match) -> str:
        nonlocal missing
        key, default = m.group(1).strip(), m.group(2)
        if key in ctx:
            vals = _list(ctx[key])
            if len(vals) != 1:
                raise ValueError(f"policy variable {key} needs a single-valued key")
            return str(vals[0])
        if default is not None:
            return default
        missing = True
        return ""

    out = _VARIABLE.sub(sub, policy_value)
    return None if missing else out


def _one(op: str, policy_value: str | None, ctx_value: str) -> bool:
    if policy_value is None:
        return False
    if op in ("StringEquals", "StringNotEquals", "ArnEquals", "ArnNotEquals"):
        return policy_value == ctx_value if not op.startswith("Arn") else _glob(policy_value, ctx_value)
    if op in ("StringEqualsIgnoreCase", "StringNotEqualsIgnoreCase"):
        return policy_value.lower() == ctx_value.lower()
    if op in ("StringLike", "StringNotLike", "ArnLike", "ArnNotLike"):
        return _glob(policy_value, ctx_value)
    if op == "Bool":
        return str(policy_value).lower() == str(ctx_value).lower()
    raise ValueError(op)


def condition_holds(condition: dict | None, ctx: dict) -> bool:
    for raw_op, block in (condition or {}).items():
        op, if_exists, qualifier = raw_op, False, None
        if ":" in op:
            qualifier, op = op.split(":", 1)
            if qualifier not in ("ForAnyValue", "ForAllValues"):
                raise ValueError(f"unsupported condition qualifier {qualifier}")
        if op.endswith("IfExists"):
            op, if_exists = op[: -len("IfExists")], True
        for key, values in block.items():
            present = key in ctx
            if op == "Null":
                want_absent = str(_list(values)[0]).lower() == "true"
                if want_absent == present:
                    return False
                continue
            if op not in _STRING_OPS:
                raise ValueError(f"unsupported condition operator {raw_op}")
            if not present:
                if if_exists or op in _NEGATED or qualifier == "ForAllValues":
                    continue
                return False
            ctx_values = [str(v) for v in _list(ctx[key])]
            pol_values = [resolve(str(v), ctx) for v in _list(values)]
            positive = op not in _NEGATED
            base = op.replace("Not", "") if not positive else op
            if qualifier == "ForAllValues":
                ok = all(any(_one(base, p, c) for p in pol_values) for c in ctx_values)
                ok = ok if positive else not ok
            elif qualifier == "ForAnyValue":
                ok = any(any(_one(base, p, c) for p in pol_values) for c in ctx_values)
                ok = ok if positive else not ok
            else:
                hit = any(_one(base, p, c) for p in pol_values for c in ctx_values)
                ok = hit if positive else not hit
            if not ok:
                return False
    return True


def statement_applies(st: dict, action: str, arn: str, ctx: dict) -> bool:
    if "Action" in st:
        if not any(action_matches(p, action) for p in _list(st["Action"])):
            return False
    elif "NotAction" in st:
        if any(action_matches(p, action) for p in _list(st["NotAction"])):
            return False
    else:
        raise ValueError(f"statement {st.get('Sid')} has neither Action nor NotAction")
    if "Resource" in st:
        if not any(resource_matches(p, arn) for p in _list(st["Resource"])):
            return False
    elif "NotResource" in st and any(resource_matches(p, arn) for p in _list(st["NotResource"])):
        return False
    for k in st:
        if k not in ("Sid", "Effect", "Action", "NotAction", "Resource", "NotResource", "Condition"):
            raise ValueError(f"statement {st.get('Sid')}: unsupported element {k}")
    return condition_holds(st.get("Condition"), ctx)


@dataclass(frozen=True)
class Decision:
    result: str
    by: tuple[str, ...]  # the Sids that decided it

    @property
    def allowed(self) -> bool:
        return self.result == ALLOW


def evaluate(policies: list[dict], action: str, arn: str, ctx: dict | None = None) -> Decision:
    ctx = ctx or {}
    denies, allows = [], []
    for doc in policies:
        for st in _list(doc["Statement"]):
            if statement_applies(st, action, arn, ctx):
                (denies if st["Effect"] == "Deny" else allows).append(st.get("Sid", "?"))
    if denies:
        return Decision(EXPLICIT_DENY, tuple(denies))
    if allows:
        return Decision(ALLOW, tuple(allows))
    return Decision(IMPLICIT_DENY, ())


def role_policies(rendered: dict, role: str) -> list[dict]:
    """The identity policies of a GitHub role: its inline policy, the two shared managed policies and,
    for deploy, its control-tag policy (ADR 0015)."""
    own = [rendered["deploy_only"]["tag_control"]] if role == "deploy" else []
    return [rendered["roles"][role], rendered["shared"]["guardrails"], rendered["shared"]["network"], *own]


__all__ = ["ALLOW", "EXPLICIT_DENY", "IMPLICIT_DENY", "Decision", "evaluate", "role_policies"]
