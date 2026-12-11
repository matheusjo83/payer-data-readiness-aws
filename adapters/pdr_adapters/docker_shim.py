"""`docker` on PATH for the pinned upstream workload (D-27).

Upstream v3.5.0 reaches its host only by running the `docker` program (docs/11, section 2). This
program takes its place, so the upstream code runs unchanged. It implements exactly the
subcommands upstream uses and refuses anything else with exit code 2.

PDR_PLATFORM selects the backend:

  local (default)  every call goes to the real Docker CLI, unchanged: the reference run.
  aws              no Docker engine next to the workload:
                     exec <database container> psql ...  -> psql with the database's DSN
                     stats                               -> no samples (empty output, exit 0)
                     compose config --format json        -> the project name
                     compose rm / up of the databases    -> drop and recreate their contents
                     volume rm                           -> nothing (data dropped by compose rm)
                     stop/start of payer-legacy-db       -> the legacy database outage of upstream's
                                                            failure check (failures.py, PDR_LEGACY_DB_CONTROL)
                     inspect of the Provider Access FHIR server's networks, network disconnect/connect
                       of that server (the failure check's FHIR server outage, exactly as upstream
                       issues them)                          -> the services backend, or with
                       PDR_FHIR_OUTAGE_CONTROL=proxy:<socket> the test profile's outage proxy
                       (outage_proxy.py: disconnect cuts, connect opens; HAPI untouched)
                     stop/start/restart, exec in other containers -> the services backend
                     ps --format {{.Names}} --filter name=payer-, logs <payer-...> (upstream
                       v3.8.0's log check)                   -> the services backend
                     with PDR_API_CONTROL=ecs:<cluster>/<service> (A-57, D-68): ps, logs, restart
                       of API containers and the auth server's key rotation (exec) -> api_task.py

PDR_SERVICES_BACKEND selects how other containers are controlled on the aws platform:
`docker` (a local Docker engine, for the local adapted run) or unset (refused with exit code 2:
ECS control is built with the AWS smoke test, when it can be verified).

Every call is recorded in PDR_DOCKER_LOG (JSON lines) when that variable is set.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

from . import api_task, failures, outage_proxy, reset
from .common import CONFIG_ERROR, ConfigError, dsn_dbname, log_call

# Upstream container and Compose service names (docker-compose.yml, scripts/scale_benchmark.py).
DATABASES = {
    "payer-legacy-db": ("legacy-db", "LEGACY_PG_DSN"),
    "payer-lakehouse-catalog": ("lakehouse-catalog", "LAKEHOUSE_CATALOG"),
}
SERVICES = {service: (container, env) for container, (service, env) in DATABASES.items()}
# Upstream v3.7.0 fhir/failure_check.py (item 9.4): the FHIR server it takes off the network and its
# alias; only these exact calls are passed on (A-48, D-64).
FHIR_SERVER, FHIR_ALIAS = "payer-fhir-server-provider", "fhir-server-provider"
NETWORKS_FORMAT = "{{json .NetworkSettings.Networks}}"
# The placeholder network the proxy mapping answers with (A-52, D-66): upstream disconnects the
# server from whatever network inspect names, so that name is the proxy's.
PROXY_NETWORK = "pdr-outage-proxy"


def failure_check_network_call(args: list[str]) -> bool:
    if args == ["inspect", "--format", NETWORKS_FORMAT, FHIR_SERVER]:
        return True
    if len(args) == 4 and args[:2] == ["network", "disconnect"] and args[3] == FHIR_SERVER:
        return not args[2].startswith("-")
    if len(args) == 6 and args[:4] == ["network", "connect", "--alias", FHIR_ALIAS] and args[5] == FHIR_SERVER:
        return not args[4].startswith("-")
    return False


DEFAULT_PROJECT = "payer-data-readiness"


def real_docker() -> str:
    """The Docker CLI this program stands in for: PDR_DOCKER_REAL, or the next `docker` on PATH."""
    explicit = os.environ.get("PDR_DOCKER_REAL")
    if explicit:
        return explicit
    me = Path(sys.argv[0]).resolve()
    for entry in os.environ.get("PATH", "").split(os.pathsep):
        candidate = Path(entry or ".") / "docker"
        if candidate.is_file() and os.access(candidate, os.X_OK) and candidate.resolve() != me:
            return str(candidate)
    raise ConfigError("no Docker CLI found on PATH besides the shim (set PDR_DOCKER_REAL)")


def passthrough(args: list[str]) -> int:
    return subprocess.run([real_docker(), *args]).returncode


def database_dsn(env_name: str) -> str:
    dsn = os.environ.get(env_name)
    if not dsn:
        raise ConfigError(f"{env_name} is not set")
    return dsn


def parse_psql(args: list[str]) -> tuple[str | None, list[str]]:
    """Upstream's psql arguments: -U USER -d DB, -v ON_ERROR_STOP=1 and output/command flags.
    Returns the database asked for and the remaining flags. The user is dropped: the DSN names
    the login. Any other variable is refused."""
    db, rest, i = None, [], 0
    while i < len(args):
        a = args[i]
        if a in ("-U", "-d") and i + 1 < len(args):
            if a == "-d":
                db = args[i + 1]
            i += 2
            continue
        if a == "-v" and i + 1 < len(args) and args[i + 1] == "ON_ERROR_STOP=1":
            # upstream v3.6.0 (evidence.legacy_table_digest); the shim always sets it
            i += 2
            continue
        if a.startswith("-") and set(a[1:]) <= set("Atc") and a != "-":
            rest.append(a)
            if a.endswith("c") and i + 1 < len(args):
                rest.append(args[i + 1])
                i += 1
            i += 1
            continue
        raise ConfigError(f"psql argument not supported by the shim: {a!r}")
    return db, rest


def exec_psql(container: str, psql_args: list[str]) -> int:
    _, env_name = DATABASES[container]
    dsn = database_dsn(env_name)
    asked, flags = parse_psql(psql_args)
    actual = dsn_dbname(dsn)
    if asked and actual and asked != actual:
        # Upstream's SQL names its databases (pg_database_size('payer_legacy')): a different
        # name would silently measure another database.
        raise ConfigError(f"{container}: psql asked for database {asked!r}, {env_name} names {actual!r}")
    log_call({"backend": "dsn", "op": "exec-psql", "container": container, "database": actual})
    code = subprocess.run(["psql", "-X", "-v", "ON_ERROR_STOP=1", "-d", dsn, *flags]).returncode
    if code == 0 and container == "payer-lakehouse-catalog" and any("pg_database_size" in f for f in flags):
        measure_data_path()
    return code


def measure_data_path() -> None:
    """Upstream's scale_benchmark.sizes() asks the catalog's size right where it measures the
    local data/lakehouse/ (0 MB on S3): measure the S3 prefix at the same moment and record it
    as a platform fact. A failure is recorded, never hidden, and does not change upstream's call."""
    from . import storage

    data_path = os.environ.get("LAKEHOUSE_DATA_PATH", "")
    if not storage.is_remote(data_path):
        return
    try:
        fact = {"fact": "lakehouse_object_storage", **storage.measure(data_path)}
    except Exception as exc:  # noqa: BLE001 - recorded as the fact itself
        fact = {"fact": "lakehouse_object_storage", "error": f"{type(exc).__name__}: {exc}"}
    record_fact(fact)


def record_fact(fact: dict) -> None:
    path = os.environ.get("PDR_PLATFORM_FACTS")
    log_call({"op": "platform-fact", **fact})
    if path:
        with open(path, "a", encoding="utf-8") as f:
            f.write(json.dumps(fact, sort_keys=True) + "\n")


def services(args: list[str], reason: str) -> int:
    backend = os.environ.get("PDR_SERVICES_BACKEND", "")
    log_call({"backend": backend or "none", "op": "service", "argv": args})
    if backend == "docker":
        return passthrough(args)
    raise ConfigError(f"{reason}: no services backend on this platform "
                      "(PDR_SERVICES_BACKEND=docker for a local engine; ECS control is built with the smoke test)")


def compose(args: list[str]) -> int:
    if args == ["config", "--format", "json"]:
        print(json.dumps({"name": os.environ.get("PDR_COMPOSE_PROJECT", DEFAULT_PROJECT)}))
        log_call({"backend": "dsn", "op": "compose-config"})
        return 0
    if not args or args[0] not in ("rm", "up"):
        raise ConfigError(f"docker compose {' '.join(args[:1])}: not supported by the shim")
    verb, rest = args[0], args[1:]
    allowed = {"rm": {"--stop", "--force", "--volumes"}, "up": {"-d", "--build", "--wait"}}[verb]
    flags = [a for a in rest if a.startswith("-")]
    names = [a for a in rest if not a.startswith("-")]
    if set(flags) - allowed:
        raise ConfigError(f"docker compose {verb} {' '.join(sorted(set(flags) - allowed))}: not supported")
    if not names or any(n not in SERVICES for n in names):
        return services(["compose", *args], f"docker compose {verb} {' '.join(names)}")
    for name in names:
        _container, env_name = SERVICES[name]
        dsn = database_dsn(env_name)
        log_call({"backend": "dsn", "op": f"compose-{verb}", "service": name})
        if verb == "rm":
            reset.empty_database(dsn)
            if name == "lakehouse-catalog":
                reset.clear_data_path(os.environ.get("LAKEHOUSE_DATA_PATH", ""))
        else:
            reset.wait_ready(dsn)
            if name == "legacy-db":
                reset.ensure_legacy_schema(dsn)
    return 0


def aws(args: list[str]) -> int:
    if not args:
        raise ConfigError("no docker subcommand")
    cmd, rest = args[0], args[1:]
    # Upstream v3.8.0/v3.9.0 API checks (A-57, D-68): only their exact calls. ps and logs serve the
    # log check; restart and the auth server's exec go to ECS when PDR_API_CONTROL names the API
    # service, else on to the services backend below.
    if cmd == "ps" and rest != api_task.PS_ARGS:
        raise ConfigError("docker ps: only upstream's `ps --format {{.Names}} --filter name=payer-` is supported")
    if cmd == "logs" and (len(rest) != 1 or not rest[0].startswith("payer-")):
        raise ConfigError("docker logs: only `docker logs <payer-... container>` is supported")
    api = api_task.control()
    if api and cmd in ("ps", "logs", "restart", "exec") and not (cmd == "exec" and rest[:1] != [api_task.AUTH_CONTAINER]):
        code = api_task.handle(cmd, rest, *api)
        if code is not None:
            return code
        if cmd != "restart":
            raise ConfigError(f"docker {cmd} {' '.join(rest[:1])}: not mapped to the API task")
    if cmd in ("ps", "logs"):
        return services(args, f"docker {cmd}")
    if cmd == "exec":
        if not rest or rest[0].startswith("-"):
            raise ConfigError("docker exec options are not supported by the shim")
        container, inner = rest[0], rest[1:]
        if container in DATABASES and inner[:1] == ["psql"]:
            return exec_psql(container, inner[1:])
        return services(args, f"docker exec {container}")
    if cmd == "stats":
        # No containers to sample; database resources are platform metrics (recorded later
        # under platform.aws.*). Upstream skips a sampling round with no output.
        log_call({"backend": "none", "op": "stats", "containers": [a for a in rest if not a.startswith("-")]})
        return 0
    if cmd == "compose":
        return compose(rest)
    if cmd == "volume" and rest[:1] == ["rm"]:
        log_call({"backend": "dsn", "op": "volume-rm", "volumes": [a for a in rest[1:] if not a.startswith("-")]})
        return 0
    if cmd in ("stop", "start") and rest == [failures.LEGACY_CONTAINER]:
        return failures.legacy_outage(cmd, rest[0], real_docker=real_docker())
    if cmd in ("stop", "start", "restart"):
        return services(args, f"docker {cmd}")
    if cmd == "kill":
        # v3.7.0 item 9.1: provider_api_check kills the gateway while an export runs, then starts it
        if not rest or any(a.startswith("-") for a in rest):
            raise ConfigError("docker kill options are not supported by the shim")
        return services(args, f"docker kill {' '.join(rest)}")
    if cmd in ("inspect", "network"):
        if failure_check_network_call(args):
            control = os.environ.get("PDR_FHIR_OUTAGE_CONTROL", "")
            if control:
                return proxy_outage(args, control)
            return services(args, f"docker {cmd} {FHIR_SERVER}")
        raise ConfigError(f"docker {cmd}: only the failure check's calls on {FHIR_SERVER} are supported")
    raise ConfigError(f"docker {cmd}: not supported by the shim")


def proxy_outage(args: list[str], control: str) -> int:
    """The failure check's FHIR server outage through the test profile's proxy (A-52, D-66):
    inspect names the proxy's placeholder network, disconnect cuts, connect opens. HAPI itself is
    never stopped or restarted."""
    kind, _, path = control.partition(":")
    if kind != "proxy" or not path:
        raise ConfigError("PDR_FHIR_OUTAGE_CONTROL: expected proxy:<control socket>")
    if args[0] == "inspect":
        print(json.dumps({PROXY_NETWORK: {}}))
        log_call({"backend": "proxy", "op": "inspect"})
        return 0
    network = args[2] if args[1] == "disconnect" else args[4]
    if network != PROXY_NETWORK:
        raise ConfigError(f"docker network {args[1]} {network}: the proxy mapping answers only {PROXY_NETWORK}")
    verb, want = ("cut", "cut") if args[1] == "disconnect" else ("open", "open")
    try:
        answer = outage_proxy.command(path, verb)
    except (OSError, ValueError) as exc:
        log_call({"backend": "proxy", "op": verb, "error": str(exc)})
        print(f"docker (pdr shim): outage proxy {verb}: {exc}", file=sys.stderr)
        return 1
    log_call({"backend": "proxy", "op": verb, "state": answer.get("state"), "closed": answer.get("closed")})
    return 0 if answer.get("state") == want else 1


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    platform = os.environ.get("PDR_PLATFORM", "local")
    try:
        if platform == "local":
            log_call({"backend": "docker", "op": "passthrough", "argv": args[:2]})
            return passthrough(args)
        if platform == "aws":
            return aws(args)
        raise ConfigError(f"PDR_PLATFORM={platform!r}: expected local or aws")
    except (ConfigError, reset.ResetError) as exc:
        log_call({"op": "refused", "argv": args[:2], "error": str(exc)})
        print(f"docker (pdr shim): {exc}", file=sys.stderr)
        return CONFIG_ERROR


if __name__ == "__main__":
    sys.exit(main())
