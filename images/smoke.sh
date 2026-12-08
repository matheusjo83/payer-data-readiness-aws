#!/usr/bin/env bash
# Single-quoted commands are expanded inside the container, not here (SC2016 by design).
# shellcheck disable=SC2016
# Smoke test of the images built by images/build.sh, on this machine's architecture (0.3-01).
# Every check runs without network (--network none), so nothing is downloaded at run time.
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
COMMIT="$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["pinned"]["commit"])' "$ROOT/upstream.lock")"
fail=0
check() {  # check NAME EXPECTED_EXIT IMAGE CMD...
  local name="$1" want="$2" image="$3"; shift 3
  local out rc=0
  out="$(docker run --rm --network none --entrypoint "$1" "$image" "${@:2}" 2>&1)" || rc=$?
  if [[ "$rc" == "$want" ]]; then echo "ok   $name"; else echo "FAIL $name (exit $rc, expected $want): ${out: -400}"; fail=1; fi
}
P=pdr-pipeline:local
check "pipeline: non-root user 10001" 0 $P sh -c 'test "$(id -u)" = 10001'
check "pipeline: upstream at the pinned commit with 2 listed patches" 0 $P sh -c \
  "grep -q ' $COMMIT\$' /opt/upstream/UPSTREAM && test \$(wc -l < /opt/upstream/PATCHES) = 2 && test -f /opt/upstream/Makefile && test -f /opt/upstream/scripts/scale_benchmark.py"
check "pipeline: Python packages import" 0 $P python -c \
  "import duckdb, dbt.version, splink, psycopg, pyarrow, jwt, cryptography, boto3, yaml; assert duckdb.__version__ == '1.5.6'"
check "pipeline: DuckDB extensions load offline" 0 $P python -c \
  "import duckdb; c = duckdb.connect(); c.execute('SET autoinstall_known_extensions = false'); [c.execute(f'LOAD {e}') for e in ('ducklake', 'postgres', 'httpfs', 'aws')]"
check "pipeline: Java 17" 0 $P sh -c 'java -version 2>&1 | grep -q "version \"17\."'
check "pipeline: psql and make" 0 $P sh -c 'psql --version && make --version > /dev/null'
check "pipeline: pdr-step --help" 0 $P pdr-step --help
check "pipeline: unknown step exits 2" 2 $P pdr-step no-such-step
check "pipeline: docker shim refuses unknown calls" 2 $P docker ps
check "pipeline: no real Docker CLI in the image" 0 $P sh -c 'test "$(command -v docker)" = /opt/adapters/bin/docker'
A=pdr-api:local
check "api: non-root, packages import" 0 $A sh -c 'test "$(id -u)" = 10001 && python -c "import jwt, cryptography, psycopg"'
check "api: gateway and authorization server present" 0 $A sh -c 'test -f /opt/gateway/gateway.py && test -f /opt/auth/server.py'
check "api: gateway starts (--help)" 0 $A python -I /opt/gateway/gateway.py --help
check "api: outage proxy of the test profile present (--help)" 0 $A python -I /opt/pdr/outage_proxy.py --help
check "dashboard: streamlit and extensions offline" 0 pdr-dashboard:local python -c \
  "import streamlit, duckdb; c = duckdb.connect(); c.execute('SET autoinstall_known_extensions = false'); c.execute('LOAD ducklake'); c.execute('LOAD postgres')"
check "legacy-db: PostgreSQL 16 with wal2json" 0 pdr-legacy-db:local sh -c \
  'postgres --version | grep -q " 16\." && test -f "$(pg_config --pkglibdir 2>/dev/null || echo /usr/lib/postgresql/16/lib)/wal2json.so"'
exit $fail
