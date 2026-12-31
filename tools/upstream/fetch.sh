#!/usr/bin/env bash
# Fetch the pinned upstream release into the git-ignored .upstream/ directory (D-26).
#
#   tools/upstream/fetch.sh            # then: docker buildx build --build-context upstream=.upstream ...
#
# Reads repository, tag and commit from upstream.lock, clones the tag (read-only use: nothing is
# ever pushed), and refuses to continue unless the checked-out commit equals the pinned SHA.
# An existing .upstream/ is reused only if it is clean and at the pinned SHA.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
DEST="$ROOT/.upstream"

read -r REPO TAG SHA < <(python3 -I -c '
import json, sys
lock = json.load(open(sys.argv[1]))
p = lock["pinned"]
print(lock["repository"], p["tag"], p["commit"])
' "$ROOT/upstream.lock")

[[ "$REPO" =~ ^https://[A-Za-z0-9][A-Za-z0-9./_-]+$ && "$TAG" =~ ^[A-Za-z0-9][A-Za-z0-9._-]*$ ]] || { echo "upstream.lock: not an https repository and a tag" >&2; exit 1; }
[[ "$SHA" =~ ^[0-9a-f]{40}$ ]] || { echo "upstream.lock: commit is not a full SHA" >&2; exit 1; }

if [[ -d "$DEST/.git" ]]; then
  if [[ "$(git -C "$DEST" rev-parse HEAD)" == "$SHA" && -z "$(git -C "$DEST" status --porcelain)" ]]; then
    echo "upstream $TAG already at $SHA (clean)"
    exit 0
  fi
  echo "existing .upstream/ is not a clean checkout of $SHA; remove it and run again" >&2
  exit 1
fi

tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT
git -c advice.detachedHead=false clone --quiet --depth 1 --branch "$TAG" "$REPO.git" "$tmp/upstream"
actual="$(git -C "$tmp/upstream" rev-parse HEAD)"
if [[ "$actual" != "$SHA" ]]; then
  echo "tag $TAG resolves to $actual, but upstream.lock pins $SHA: refusing (the tag may have moved)" >&2
  exit 1
fi
git -C "$tmp/upstream" remote set-url --push origin "no-push://upstream-is-read-only"
mv "$tmp/upstream" "$DEST"
echo "upstream $TAG fetched at $SHA"
