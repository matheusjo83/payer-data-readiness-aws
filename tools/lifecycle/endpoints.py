"""Custom AWS endpoints are never used against real AWS (D-88, TLS): botocore honours
AWS_ENDPOINT_URL and AWS_ENDPOINT_URL_<SERVICE>, which would send signed requests, and the session
token, to whatever they name, plain HTTP included. Only the fake cloud (moto on a loopback address,
pdr_lifecycle.fake) uses them. Standard library only."""

from __future__ import annotations

import os


def endpoint_overrides(env=None) -> list[str]:
    """The names of the endpoint overrides set in env (os.environ by default)."""
    env = os.environ if env is None else env
    return sorted(k for k, v in env.items() if k.upper().startswith("AWS_ENDPOINT_URL") and v)


def refusal(env=None) -> str:
    """"" when no override is set; otherwise why a real-AWS session is refused."""
    found = endpoint_overrides(env)
    return f"custom AWS endpoint set ({', '.join(found)}): never against real AWS; unset it" if found else ""
