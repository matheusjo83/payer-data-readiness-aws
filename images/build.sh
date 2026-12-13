#!/usr/bin/env bash
# Build the images locally for this machine's architecture (0.3-01).
#
#   images/build.sh [pipeline|api|dashboard|legacy-db ...]   (default: all)
#
# pipeline, api: this repository's Dockerfiles. dashboard, legacy-db: upstream's own Dockerfiles,
# unchanged; their moving base tags (python:3.12-slim, postgres:16) are replaced by the pinned
# digests through BuildKit named contexts. Tags: pdr-<name>:local. No push.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
# A fresh, dedicated copy: never one that test runs have written data/ into.
UP="$ROOT/.build/image-context/upstream"
"$ROOT/tools/upstream/prepare.sh" "$UP" > /dev/null
# Upstream's .dockerignore keeps only what its own images copy (requirements.txt, dashboard/,
# ingestion/lakehouse.py); BuildKit applies it to a named context too, which would leave the
# pipeline image without upstream's code. The build-only copy drops it (no file content changes).
rm -f "$UP/.dockerignore"
PYTHON="docker-image://python:3.12-slim@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016"
POSTGRES="docker-image://postgres:16@sha256:ce81150802644ddfac1db4da9e63be6f2a3818aa6ee98a7a28838aeea65dc37a"

# Reproducible builds of this repository's images (A-81, O-2): the commit time as
# SOURCE_DATE_EPOCH, and file times clamped to it in the output. publish.yml rebuilds without
# cache and requires the same image ID.
export SOURCE_DATE_EPOCH="${SOURCE_DATE_EPOCH:-$(git -C "$ROOT" log -1 --format=%ct)}"
build() {
  local name="$1"; shift
  echo "== pdr-$name:local"
  docker buildx build --load --provenance=false -t "pdr-$name:local" "$@"
}
# A dedicated docker-container builder, BuildKit pinned by digest: the docker driver refuses
# rewrite-timestamp with the containerd image store ("conflicts with unpack", measured). publish.yml
# prunes this builder's cache before its rebuild.
PDR_BUILDER="${PDR_BUILDER:-pdr-build}"
BUILDKIT="moby/buildkit:buildx-stable-1@sha256:806a47f64ca083ba5729962932a9a5221cce2caf09948e20e671161835091f0c"
build_reproducible() {
  local name="$1"; shift
  docker buildx inspect "$PDR_BUILDER" > /dev/null 2>&1 \
    || docker buildx create --name "$PDR_BUILDER" --driver docker-container --driver-opt "image=$BUILDKIT" > /dev/null
  echo "== pdr-$name:local (SOURCE_DATE_EPOCH=$SOURCE_DATE_EPOCH, builder $PDR_BUILDER)"
  docker buildx build --builder "$PDR_BUILDER" --provenance=false --build-arg "SOURCE_DATE_EPOCH=$SOURCE_DATE_EPOCH" \
    --output "type=docker,name=pdr-$name:local,rewrite-timestamp=true" "$@"
}
for name in "${@:-pipeline api dashboard legacy-db}"; do
  for n in $name; do
    case "$n" in
      pipeline|api) build_reproducible "$n" -f "$ROOT/images/$n/Dockerfile" --build-context "upstream=$UP" "$ROOT" ;;
      dashboard) build dashboard --build-context "python:3.12-slim=$PYTHON" -f "$UP/dashboard/Dockerfile" "$UP" ;;
      legacy-db) build legacy-db --build-context "postgres:16=$POSTGRES" "$UP/legacy_db" ;;
      *) echo "unknown image $n" >&2; exit 2 ;;
    esac
  done
done
