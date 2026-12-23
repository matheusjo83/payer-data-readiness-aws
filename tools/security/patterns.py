"""Sensitive-value patterns shared by the repository check and the sanitizer (D-44).

DETECT: what tools/checks/check_repo.py refuses in tracked files (a match anywhere in a line).
REPLACE: the whole value of each kind, for tools/security/sanitize.py. Every DETECT kind has a
REPLACE rule (asserted by tests/test_sanitize.py), so what the repository refuses is what the
sanitizer removes; REPLACE also covers shapes that only appear at run time (tokens).

The two documented placeholder accounts (111111111111, 222222222222) are allowed by DETECT.
"""

import re

# In escaped text the letter of "\\n" or "\\t" comes just before the value: it is no part of a word (0.8-103).
AFTER_ESCAPE = r"(?<=\\[bfnrt])"
WORD = rf"(?:\b|{AFTER_ESCAPE})"

DETECT = {
    "12-digit number (possible AWS account ID)": re.compile(
        rf"(?:(?<![0-9A-Za-z])|{AFTER_ESCAPE})(?!1{{12}}(?![0-9])|2{{12}}(?![0-9]))[0-9]{{12}}(?![0-9A-Za-z])"),
    # ARNs whose account field is a literal: empty (S3), interpolated (${...}) and the two
    # documented placeholders are allowed (D-18 forbids ARNs carrying account IDs).
    "ARN with an account ID": re.compile(
        r"arn:aws[a-z-]*:[a-z0-9-]+:[a-z0-9-]*:(?!(?:1{12}|2{12})?:|\$\{)[^:\s\"']+:"),
    "AWS access key ID": re.compile(WORD + r"(?:AKIA|ASIA)[0-9A-Z]{16}\b"),
    # IAM unique IDs (A-69): a role's (AROA) appears in an assumed-role session's UserId, a user's
    # (AIDA) in GetCallerIdentity; groups, policies and instance profiles for completeness. Not a
    # credential, but stable and tied to one principal of one account.
    "AWS unique ID": re.compile(WORD + r"(?:AROA|AIDA|AGPA|ANPA|ANVA|AIPA)[0-9A-Z]{16,17}\b"),
    "secret access key assignment": re.compile(r"aws_secret_access_key\s*[=:]", re.IGNORECASE),
    "resource endpoint": re.compile(
        r"[a-z0-9-]+\.(?:[a-z0-9-]+\.)?(?:rds|execute-api|elb|cloudfront|lambda-url)\.[a-z0-9.-]*amazonaws\.com"
        r"|[a-z0-9-]+\.cloudfront\.net"),
    # PEM private keys (A-60, D-68): upstream writes PKCS#8 (`PRIVATE KEY`: its signing keys in
    # smart_auth, the clients' and gateways' keys), openssl writes PKCS#8 too (the equivalence TLS
    # key); PKCS#1 RSA, EC, encrypted PKCS#8 and OpenSSH keys are covered as well.
    "PEM private key": re.compile(r"-----BEGIN (?:RSA |EC |DSA |OPENSSH |ENCRYPTED )?PRIVATE KEY-----"),
}

# Order matters: whole ARNs and endpoints first, so an account ID inside them is replaced once.
REPLACE = {
    # First: the whole block, header to footer (also inside JSON, where line breaks are "\\n", or JSON in JSON, "\\\\n"); a
    # block cut before its footer loses the header and every base64 character after it.
    "private-key": (re.compile(r"-----BEGIN (RSA |EC |DSA |OPENSSH |ENCRYPTED )?PRIVATE KEY-----"
                               r"(?:.*?-----END \1?PRIVATE KEY-----|(?:[A-Za-z0-9+/=\s]|\\+[nr])*)", re.DOTALL),
                    "PEM private key"),
    # A backslash is never part of an ARN: it escapes the quote that follows it (0.8-103). The resource may be
    # empty (D-117).
    "arn": (re.compile(r"arn:aws[a-z-]*:[a-z0-9-]+:[a-z0-9-]*:[0-9]{12}:[^\s\"'\\<>,;)\]}]*"),
            "ARN with an account ID"),
    "endpoint": (DETECT["resource endpoint"], "resource endpoint"),
    # The whole assignment: the key name alone is what DETECT refuses. A closing quote goes only with its opening one.
    "secret": (re.compile(r"(?i)aws_secret_access_key(?:\\*[\"'])?\s*[=:]\s*(\\*[\"'])?[A-Za-z0-9/+=]{16,}(?(1)(?:\1)?)"),
               "secret access key assignment"),
    "access-key": (DETECT["AWS access key ID"], "AWS access key ID"),
    "unique-id": (DETECT["AWS unique ID"], "AWS unique ID"),
    "token": (re.compile(WORD + r"eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}"
                         r"|" + WORD + r"(?:ghp|gho|ghs|ghu|github_pat)_[A-Za-z0-9_]{20,}"
                         r"|(?:FwoGZXIvYXdz|IQoJb3JpZ2lu)[A-Za-z0-9+/=]{20,}"  # AWS session tokens
                         r"|(?i:(?<=x-amz-signature=)|(?<=x-amz-security-token=))[A-Za-z0-9%+/=_-]{20,}"  # presigned URLs
                         r"|(?i:(?<=bearer )|(?<=x-amz-security-token: ))[A-Za-z0-9._~+/=-]{20,}"), None),
    "account": (re.compile(rf"(?:(?<![0-9A-Za-z])|{AFTER_ESCAPE})[0-9]{{12}}(?![0-9A-Za-z])"),
                "12-digit number (possible AWS account ID)"),
}
