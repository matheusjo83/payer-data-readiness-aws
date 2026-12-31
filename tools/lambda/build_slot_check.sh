#!/usr/bin/env bash
# Build the slot check Lambda package (ADR 0003) for arm64 (the function's architecture):
#
#   tools/upstream/fetch.sh && tools/lambda/build_slot_check.sh   -> .build/lambda/slot_check.zip
#
# Contents: infra/lambda/slot_check/handler.py, upstream's ingestion/*.py from the prepared copy
# (with the listed patches), adapters/pdr_adapters/{__init__,common,environment}.py, and wheels
# for psycopg and duckdb at upstream's pins, manylinux 2.28 or 2014 aarch64 (the python3.12 Lambda
# runtime is Amazon Linux 2023, glibc 2.34), Python 3.12. No AWS call.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
OUT="$ROOT/.build/lambda"
PKG="$OUT/slot_check"
UP="$ROOT/.build/lambda-upstream"
"$ROOT/tools/upstream/prepare.sh" "$UP" > /dev/null
rm -rf "$PKG" && mkdir -p "$PKG/upstream/ingestion" "$PKG/pdr_adapters"
cp "$ROOT/infra/lambda/slot_check/handler.py" "$PKG/"
cp "$UP"/ingestion/*.py "$PKG/upstream/ingestion/"
cp "$ROOT"/adapters/pdr_adapters/{__init__,common,environment}.py "$PKG/pdr_adapters/"
# Both, or nothing: a pin written in another form is not a package without it (0.8-111).
mapfile -t pins < <(sed -nE 's/^((duckdb|psycopg\[binary\])==[^[:space:];#\\]+).*/\1/p' "$UP/requirements.txt")
[[ ${#pins[@]} -eq 2 ]] || { echo "expected the pins of duckdb and psycopg[binary], found: ${pins[*]:-none}" >&2; exit 1; }
python3 -m pip install --quiet --disable-pip-version-check --no-compile --target "$PKG" \
  --platform manylinux_2_28_aarch64 --platform manylinux2014_aarch64 --implementation cp --python-version 3.12 --only-binary=:all: "${pins[@]}"
# Fixed timestamps and order, so the same inputs give the same archive.
python3 - "$PKG" "$OUT/slot_check.zip" <<'PY'
import os, sys, zipfile
src, dest = sys.argv[1], sys.argv[2]
with zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED) as z:
    for path in sorted(os.path.relpath(os.path.join(d, f), src) for d, _, fs in os.walk(src) for f in fs):
        info = zipfile.ZipInfo(path, date_time=(1980, 1, 1, 0, 0, 0))
        info.external_attr = 0o644 << 16
        info.compress_type = zipfile.ZIP_DEFLATED
        z.writestr(info, open(os.path.join(src, path), "rb").read())
PY
echo "$(sha256sum "$OUT/slot_check.zip" | cut -d' ' -f1)  .build/lambda/slot_check.zip ($(du -sh "$PKG" | cut -f1) unpacked)"
