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
  "import duckdb, dbt.version, splink, psycopg, pyarrow, jwt, cryptography, boto3, yaml, jinja2; assert duckdb.__version__ == '1.5.6'"
check "pipeline: dbt's experimental parser is not in the image (D-125)" 0 $P sh -c \
  '! command -v dbt-core-experimental-parser && ! python -c "import importlib.metadata as m; m.version(\"dbt-core-experimental-parser\")" 2> /dev/null && dbt --version > /dev/null'
check "pipeline: DuckDB extensions load offline" 0 $P python -c \
  "import duckdb; c = duckdb.connect(); c.execute('SET autoinstall_known_extensions = false'); [c.execute(f'LOAD {e}') for e in ('ducklake', 'postgres', 'httpfs', 'aws')]"
# Upstream v3.10.0 (Phase 12): its own offline fixtures of the FHIR reference contract, audit and history.
for t in fhir/test_reference_integrity fhir/test_reference_audit fhir/test_reference_regression scripts/test_reference_history; do
  check "pipeline: upstream's $t passes offline" 0 $P sh -c "cd /opt/upstream && PYTHONDONTWRITEBYTECODE=1 python $t.py"
done
check "pipeline: Java 17" 0 $P sh -c 'java -version 2>&1 | grep -q "version \"17\."'
check "pipeline: psql and make" 0 $P sh -c 'psql --version && make --version > /dev/null'
check "pipeline: pdr-step --help" 0 $P pdr-step --help
check "pipeline: unknown step exits 2" 2 $P pdr-step no-such-step
check "pipeline: docker shim refuses unknown calls" 2 $P docker ps
check "pipeline: no real Docker CLI in the image" 0 $P sh -c 'test "$(command -v docker)" = /opt/adapters/bin/docker'
check "pipeline: key init and the key spec present; key directories owned by 10001 (A-58)" 0 $P sh -c \
  'python -I /opt/adapters/pdr_adapters/key_init.py --help > /dev/null && test -f /opt/adapters/smart-keys.json && test "$(stat -c %u:%a /opt/upstream/data/fhir_auth/keys)" = 10001:700 && test "$(stat -c %u:%a /opt/upstream/data/fhir_auth/gateway)" = 10001:700'
check "pipeline: key init refuses a missing key (A-58)" 3 $P python -I /opt/adapters/pdr_adapters/key_init.py --root /tmp/k --file PDR_KEY_X=keys/x.pem
# 0.8-76, 0.8-83: as the ECS task runs it, read-only root and only the declared volumes writable.
# `views` writes into upstream's tree (dbt/macros), so it passes only in the working copy; with a
# root-owned /scratch (Fargate's default for an undeclared volume) the step must fail cleanly (exit 2).
ro_check() {  # ro_check NAME EXPECTED_EXIT DOCKER_OPTION... -- CMD...
  local name="$1" want="$2" opts=() out rc=0; shift 2
  while [[ "$1" != -- ]]; do opts+=("$1"); shift; done; shift
  out="$(docker run --rm --network none --read-only "${opts[@]}" --entrypoint sh $P -c "$*" 2>&1)" || rc=$?
  if [[ "$rc" == "$want" ]]; then echo "ok   $name"; else echo "FAIL $name (exit $rc, expected $want): ${out: -400}"; fail=1; fi
}
ro_check "pipeline: read-only root, a step runs in the working copy under /scratch (0.8-83)" 0 -- \
  'test "$(stat -c %u:%a /scratch)" = 10001:700 && pdr-step views > /dev/null && test -f /scratch/results/views.json && test -f /scratch/upstream/.pdr-working-copy'
ro_check "pipeline: read-only root, a root-owned /scratch fails cleanly (exit 2)" 2 \
  --mount type=tmpfs,destination=/scratch,tmpfs-mode=0755 -- 'test "$(stat -c %u /scratch)" = 0 && pdr-step seed > /dev/null'
A=pdr-api:local
check "api: non-root, packages import" 0 $A sh -c 'test "$(id -u)" = 10001 && python -c "import jwt, cryptography, psycopg"'
check "api: gateway and authorization server present" 0 $A sh -c 'test -f /opt/gateway/gateway.py && test -f /opt/auth/server.py'
check "api: gateway starts (--help)" 0 $A python -I /opt/gateway/gateway.py --help
check "api: outage proxy of the test profile present (--help)" 0 $A python -I /opt/pdr/outage_proxy.py --help
check "api: key init present; key directories owned by 10001 (A-58)" 0 $A sh -c \
  'python -I /opt/pdr/key_init.py --help > /dev/null && test "$(stat -c %u:%a /run/pdr/fhir_auth/keys)" = 10001:700 && test "$(stat -c %u:%a /run/pdr/fhir_auth/gateway)" = 10001:700'
check "dashboard: streamlit and extensions offline" 0 pdr-dashboard:local python -c \
  "import streamlit, duckdb; c = duckdb.connect(); c.execute('SET autoinstall_known_extensions = false'); c.execute('LOAD ducklake'); c.execute('LOAD postgres')"
check "legacy-db: PostgreSQL 16 with wal2json" 0 pdr-legacy-db:local sh -c \
  'postgres --version | grep -q " 16\." && test -f "$(pg_config --pkglibdir 2>/dev/null || echo /usr/lib/postgresql/16/lib)/wal2json.so"'

# Key delivery as in the ECS task (A-58): images/key-delivery.compose.yml. A synthetic key made in
# the API image (no network); a valid key reaches the reader, an invalid one stops the start.
KD=(docker compose -f "$ROOT/images/key-delivery.compose.yml")
KEY="$(docker run --rm --network none --entrypoint python $A -c \
  'from cryptography.hazmat.primitives import serialization as s; from cryptography.hazmat.primitives.asymmetric import ec; print(ec.generate_private_key(ec.SECP384R1()).private_bytes(s.Encoding.PEM, s.PrivateFormat.PKCS8, s.NoEncryption()).decode(), end="")')"
kd_down() { PDR_KEY_GATEWAY_PROVIDER_ACCESS=x "${KD[@]}" down -v --remove-orphans > /dev/null 2>&1 || true; }
kd_down
# `compose run`: starts pdr-keys first and the reader only if it completed successfully (ECS
# dependsOn SUCCESS); its exit code is the reader's.
kd_started() {  # whether any reader container ever started (none or never started: no)
  local c
  for c in $(docker ps -aq --filter label=com.docker.compose.project=pdr-key-delivery --filter label=com.docker.compose.service=gateway); do
    [[ "$(docker inspect -f '{{.State.StartedAt}}' "$c")" != 0001-01-01T00:00:00Z ]] && { echo yes; return; }
  done
  echo no
}
if out="$(PDR_KEY_GATEWAY_PROVIDER_ACCESS="$KEY" "${KD[@]}" run --rm gateway 2>&1)" \
   && out+="$(docker logs pdr-key-delivery-pdr-keys-1 2>&1)" \
   && grep -q "signed an assertion: True" <<< "$out" && grep -q '"key_init": "done"' <<< "$out" && ! grep -q "PRIVATE KEY" <<< "$out"; then
  echo "ok   key delivery: init writes 0400, the reader starts after it and reads through a read-only volume"
else echo "FAIL key delivery (valid key): ${out: -600}"; fail=1; fi
kd_down
out="$(PDR_KEY_GATEWAY_PROVIDER_ACCESS="not a key ${KEY:40:24}" "${KD[@]}" run --rm gateway 2>&1)" && rc=0 || rc=$?
out+="$(docker logs pdr-key-delivery-pdr-keys-1 2>&1)"
started="$(kd_started)"
if [[ "$rc" != 0 && "$started" == no ]] && grep -q "not one PEM private key" <<< "$out" && ! grep -qF "${KEY:40:24}" <<< "$out"; then
  echo "ok   key delivery: an invalid key stops the init container, the reader never starts, the value is not logged"
else echo "FAIL key delivery (invalid key; exit $rc, reader started: $started): ${out: -600}"; fail=1; fi
kd_down
exit $fail
