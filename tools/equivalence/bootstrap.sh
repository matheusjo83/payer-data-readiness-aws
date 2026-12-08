#!/usr/bin/env bash
# Infrastructure of the adapted side of the equivalence run (0.3-09), as RDS and S3 will provide it:
#
#   - legacy PostgreSQL 16: upstream's legacy image (wal2json) with upstream's settings, an admin
#     user standing in for the RDS master user, and the application role pdr_legacy: LOGIN,
#     REPLICATION (rds_replication on RDS), pg_monitor (R-02), no superuser; owns payer_legacy.
#   - catalog PostgreSQL 16: role pdr_lakehouse, no superuser; owns lakehouse.
#   - moto S3 emulator with the lakehouse bucket.
#
# Passwords are generated per run. The environment of the adapted run is appended to the file
# named by $GITHUB_ENV (CI) or printed for `eval` (local). Local services only; no AWS call.
#
#   eval "$(tools/equivalence/bootstrap.sh)"      (after tools/upstream/prepare.sh)
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
UP="${EQ_UPSTREAM:-$ROOT/.build/upstream}"  # the copy the adapted side runs (regression: the overlay)
PG_IMAGE="postgres:16@$(python3 -c "import json;print(json.load(open('$ROOT/upstream.lock'))['pinned']['container_images']['by_digest']['postgres:16'])")"
LEGACY_PORT=55433 CATALOG_PORT=55435 S3_PORT=55555 BUCKET=pdr-equivalence
pw() { python3 -c "import secrets;print(secrets.token_hex(16))"; }
ADMIN_PW="$(pw)" LEGACY_PW="$(pw)" CATALOG_PW="$(pw)"

docker rm -f pdr-eq-legacy pdr-eq-catalog > /dev/null 2>&1 || true
docker build -q --build-context "postgres:16=docker-image://$PG_IMAGE" -t pdr-eq-legacy-db "$UP/legacy_db" > /dev/null
docker run -d --name pdr-eq-legacy -e POSTGRES_USER=pdr_admin -e POSTGRES_PASSWORD="$ADMIN_PW" -e POSTGRES_DB=postgres \
  -p "$LEGACY_PORT:5432" pdr-eq-legacy-db postgres -c wal_level=logical -c max_replication_slots=4 \
  -c output_plugin_libraries=pgoutput,test_decoding,wal2json -c max_slot_wal_keep_size=1GB > /dev/null
docker run -d --name pdr-eq-catalog -e POSTGRES_USER=pdr_admin -e POSTGRES_PASSWORD="$ADMIN_PW" -e POSTGRES_DB=postgres \
  -p "$CATALOG_PORT:5432" "$PG_IMAGE" > /dev/null
if ! curl -fs "http://127.0.0.1:$S3_PORT/" > /dev/null 2>&1; then
  nohup moto_server -H 0.0.0.0 -p "$S3_PORT" > "${RUNNER_TEMP:-/tmp}/pdr-eq-moto.log" 2>&1 &
fi
# wait SECONDS COMMAND...: retry once a second; fail with a message when time runs out.
wait_for() {
  local n=$1; shift
  for _ in $(seq 1 "$n"); do "$@" > /dev/null 2>&1 && return 0; sleep 1; done
  echo "not ready after ${n}s: $*" >&2
  exit 1
}
for c in pdr-eq-legacy pdr-eq-catalog; do wait_for 90 docker exec "$c" pg_isready -h 127.0.0.1 -U pdr_admin -q; done
wait_for 30 curl -fs "http://127.0.0.1:$S3_PORT/"

docker exec -i pdr-eq-legacy psql -q -v ON_ERROR_STOP=1 -U pdr_admin -d postgres > /dev/null <<SQL
CREATE ROLE pdr_legacy LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE REPLICATION PASSWORD '$LEGACY_PW';
GRANT pg_monitor TO pdr_legacy;
CREATE DATABASE payer_legacy OWNER pdr_legacy;
SQL
docker exec -i pdr-eq-catalog psql -q -v ON_ERROR_STOP=1 -U pdr_admin -d postgres > /dev/null <<SQL
CREATE ROLE pdr_lakehouse LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE PASSWORD '$CATALOG_PW';
CREATE DATABASE lakehouse OWNER pdr_lakehouse;
SQL
python3 - "$S3_PORT" "$BUCKET" <<'PY'
import sys, boto3
# The emulator accepts any credentials; the same placeholder value for both.
s3 = boto3.client("s3", endpoint_url=f"http://127.0.0.1:{sys.argv[1]}", region_name="us-east-1",
                  **{f"aws_{k}": "test" for k in ("access_key_id", "secret_access_key")})
if sys.argv[2] not in [b["Name"] for b in s3.list_buckets().get("Buckets", [])]:
    s3.create_bucket(Bucket=sys.argv[2])
PY

emit() {
  if [ -n "${GITHUB_ENV:-}" ]; then
    case "$1" in *PW*|*DSN*|*CATALOG*) echo "::add-mask::${2}";; esac
    echo "$1=$2" >> "$GITHUB_ENV"
  else
    printf 'export %s=%q\n' "$1" "$2"
  fi
}
emit LEGACY_PG_DSN "host=127.0.0.1 port=$LEGACY_PORT dbname=payer_legacy user=pdr_legacy password=$LEGACY_PW"
emit LAKEHOUSE_CATALOG "host=127.0.0.1 port=$CATALOG_PORT dbname=lakehouse user=pdr_lakehouse password=$CATALOG_PW"
emit PDR_EQ_GATEWAY_LEGACY_DSN "host=host.docker.internal port=$LEGACY_PORT dbname=payer_legacy user=pdr_legacy password=$LEGACY_PW"
emit PDR_EQ_DASHBOARD_CATALOG "host=host.docker.internal port=$CATALOG_PORT dbname=lakehouse user=pdr_lakehouse password=$CATALOG_PW"
emit PDR_EQ_S3_PORT "$S3_PORT"
emit LAKEHOUSE_DATA_PATH "s3://$BUCKET/lakehouse/"
emit LAKEHOUSE_S3_ENDPOINT "127.0.0.1:$S3_PORT"
emit DBT_TARGET s3_emulator
for k in ACCESS_KEY_ID SECRET_ACCESS_KEY; do emit "AWS_$k" test; done  # emulator placeholders
emit AWS_REGION us-east-1
emit PDR_PLATFORM aws
emit PDR_SERVICES_BACKEND docker
# Upstream's failure check (v3.7.0 item 9.4) stops and starts the legacy database: here, the
# container that plays RDS (the shim's failures.py; on AWS rds:<instance>, smoke test only).
emit PDR_LEGACY_DB_CONTROL docker:pdr-eq-legacy
# Test profile of the failure check's FHIR server outage (A-52, D-66): the Provider Access gateway
# reaches HAPI through the outage proxy (compose.outage-proxy.yml), switched over a Unix socket in a
# directory of this user's, mode 0700; the proxy runs as this user too.
OUTAGE_DIR="$(mktemp -d "${RUNNER_TEMP:-/tmp}/pdr-outage.XXXXXX")"
chmod 700 "$OUTAGE_DIR"
emit PDR_OUTAGE_DIR "$OUTAGE_DIR"
emit PDR_FHIR_OUTAGE_CONTROL "proxy:$OUTAGE_DIR/control.sock"
emit PDR_OUTAGE_UID "$(id -u)"
emit PDR_OUTAGE_GID "$(id -g)"
emit PDR_OUTAGE_PORT 55580
emit PDR_OUTAGE_PROXY_SRC "$ROOT/adapters/pdr_adapters/outage_proxy.py"
emit PDR_UPSTREAM_DIR "$UP"
emit PDR_INPUTS "$ROOT/.inputs"
emit PDR_DOCKER_LOG "$ROOT/.build/eq/adapted/docker-calls.jsonl"
