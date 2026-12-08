#!/usr/bin/env bash
# Build the patched copy of the pinned upstream in .build/upstream (D-27, D-33).
#
#   tools/upstream/fetch.sh && tools/upstream/prepare.sh [OUT]   (default OUT: .build/upstream)
#
# .upstream/ (the clean checkout) is never modified: it is exported with `git archive`, then every
# patches/upstream/*.patch is checked and applied in order. Any patch that does not apply cleanly,
# or leaves a file it names unchanged, stops the build. The applied patches and their SHA-256 are written to .build/upstream/PATCHES.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
SRC="$ROOT/.upstream"
OUT="${1:-$ROOT/.build/upstream}"

[[ -d "$SRC/.git" ]] || { echo "run tools/upstream/fetch.sh first" >&2; exit 1; }
[[ -z "$(git -C "$SRC" status --porcelain)" ]] || { echo ".upstream/ is not clean" >&2; exit 1; }

case "$(realpath -m "$OUT")/" in
  "$ROOT/.build/"?*) ;;
  *) echo "OUT must be inside $ROOT/.build/ (it is deleted and recreated)" >&2; exit 2 ;;
esac
rm -rf "$OUT"
mkdir -p "$OUT"
git -C "$SRC" archive --format=tar HEAD | tar -x -C "$OUT"

echo "$(git -C "$SRC" describe --tags --exact-match HEAD) $(git -C "$SRC" rev-parse HEAD)" > "$OUT/UPSTREAM"
: > "$OUT/PATCHES"
for patch in "$ROOT"/patches/upstream/*.patch; do
  [[ -e "$patch" ]] || continue
  # patch(1), not `git apply`: inside this repository's work tree git apply resolves paths against
  # the outer repository and silently skips them.
  patch -p1 --forward --batch --silent --dry-run -d "$OUT" < "$patch"
  patch -p1 --forward --batch --silent -d "$OUT" < "$patch"
  # Every file the patch names must now differ from the pinned original.
  while read -r file; do
    if cmp -s <(git -C "$SRC" show "HEAD:$file") "$OUT/$file"; then
      echo "patch $(basename "$patch") left $file unchanged" >&2
      exit 1
    fi
  done < <(sed -n 's|^+++ b/||p' "$patch")
  echo "$(sha256sum "$patch" | cut -d' ' -f1)  $(basename "$patch")" >> "$OUT/PATCHES"
done
echo "upstream $(git -C "$SRC" rev-parse --short HEAD) prepared with $(wc -l < "$OUT/PATCHES") patch(es)"
cat "$OUT/PATCHES"
