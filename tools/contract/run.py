#!/usr/bin/env python3
"""The C1 workload run locally from its rendered contract (R-1): exactly what Terraform gives each task.

tools/contract/render.py gives the task definitions, state machines and role policies. This program
runs the C1 state machines (tools/asl/harness.py) and turns every ecs:runTask into one container
built only from its task definition: environment, secrets, volumes, read-only root, command. An
input, a variable or a permission the infrastructure does not provide is therefore missing here too.

Substitutions, all of them (docs/evidence/v0.8.0/c1-contract-review.md):
  Fargate            docker run; its documented variables (region, credentials and metadata URI);
                     memory limited to --memory
  S3, Secrets Mgr    edge.py at the real host names over TLS (run-only CA mounted as the trust
                     store), which enforces each role's rendered policy
  RDS PostgreSQL 16  the pinned images, TLS forced, a master user that is not a superuser, an
                     empty database
  Step Functions     the harness; the 60 s before a retry are not waited

A local run is a simulation: it is never evidence of a run on AWS.

    images/build.sh && python tools/contract/run.py --out DIR [--machines prepare ...]
"""

from __future__ import annotations

import argparse
import contextlib
import datetime as dt
import hashlib
import json
import os
import platform
import secrets
import shutil
import subprocess
import sys
import tempfile
import time
from importlib import metadata
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from tools.asl import harness as H
from tools.checks import iam_eval
from tools.contract import render
from tools.evidence import collector
from tools.inputs import campaign as campaign_inputs
from tools.lifecycle import campaign as K

NET, SUBNET, EDGE_IP = "pdr-contract", "169.254.170.0/24", "169.254.170.2"  # the ECS endpoint's address
EDGE_IMAGE = "pdr-contract-edge:local"
# RDS's default minor version for PostgreSQL 16 (read-only query, 2026-12-22), for both databases;
# wal2json 2.7, upstream's version, in the build made before 16.15 (a newer build does not load in 16.13);
# RDS ships its own build with the engine.
RDS_IMAGE = "postgres@sha256:5d143123fdf80462d1778cd4f24b9f7ca13c87174bca19141fb194c5a1ebca59"  # 16.13
DB_IMAGE = "pdr-contract-db:local"
WAL2JSON = "postgresql-16-wal2json=2.7-1.pgdg13+1"
LABEL = "pdr.contract=1"
GITHUB_ROLES = {"github-deploy": "deploy", "github-run": "run"}


def docker(*args: str, check: bool = True, **kw) -> subprocess.CompletedProcess:
    r = subprocess.run(["docker", *args], capture_output=True, text=True, **kw)
    if check and r.returncode:
        raise SystemExit(f"docker {args[0]} failed: {r.stderr[-1500:]}")
    return r


def isolation(cd: dict) -> list[str]:
    """What the container definition takes away: the root filesystem's writes and the Linux capabilities."""
    out = ["--read-only"] if cd["readonlyRootFilesystem"] else []
    dropped = cd["linuxParameters"]["capabilities"]
    if dropped.get("add"):
        raise SystemExit("a container definition adds Linux capabilities: not expected")
    return out + [x for c in dropped["drop"] for x in ("--cap-drop", c)]


def cleanup() -> None:
    """Only what this program created: its label and its network's name."""
    ids = docker("ps", "-aq", "--filter", f"label={LABEL}").stdout.split()
    if ids:
        docker("rm", "-f", "-v", *ids)
    if docker("network", "ls", "-q", "--filter", f"label={LABEL}").stdout.strip():
        docker("network", "rm", NET)


def tls(work: Path, hosts: list[str]) -> None:
    d = work / "tls"
    d.mkdir()
    run = lambda *a: subprocess.run(["openssl", *a], check=True, capture_output=True, cwd=d)
    run("req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "2", "-subj", "/CN=pdr contract run CA",
        "-keyout", "ca.key", "-out", "ca.crt")
    run("req", "-newkey", "rsa:2048", "-nodes", "-subj", "/CN=pdr-contract", "-keyout", "server.key", "-out", "server.csr")
    (d / "san").write_text("subjectAltName=IP:127.0.0.1," + ",".join(f"DNS:{h}" for h in hosts))
    run("x509", "-req", "-in", "server.csr", "-CA", "ca.crt", "-CAkey", "ca.key", "-CAcreateserial", "-days", "2",
        "-extfile", "san", "-out", "server.crt")
    (d / "server.key").chmod(0o644)  # a run-only key, copied with the owner PostgreSQL wants


class Run:
    def __init__(self, contract: dict, image: str, out: Path, work: Path, memory: str, key_volumes: str):
        self.c, self.image, self.out, self.work = contract, image, out, work
        self.memory, self.key_volumes = memory, key_volumes
        self.tasks: list[dict] = []
        self.lines: list[str] = []
        self.families = {t["arn"]: k for k, t in contract["tasks"].items()}
        self.passwords = {db: secrets.token_urlsafe(12) + "!#$%&()*+,-.:;<=>?[]^_{|}~" for db in contract["databases"]}
        self.port = ""

    # --- the stand-ins ---------------------------------------------------------------------------
    def roles(self) -> dict:
        guard = json.loads(render.iam_render.SNAPSHOT.read_text())
        out = {f"task-{f}": {"arn": t["task_role_arn"], "policy_sets": [
            [self.c["policies"][f"task-{f}"]], [guard["boundary"]]]} for f, t in self.c["tasks"].items()}
        for name, role in GITHUB_ROLES.items():
            out[name] = {"arn": f"arn:aws:iam::111111111111:role/pdr-github-{role}",
                         "policy_sets": [iam_eval.role_policies(guard, role)]}
        for name, r in out.items():
            r["access_key"] = "R1" + name.upper().replace("-", "")
        return out

    def start(self) -> None:
        region, buckets = self.c["region"], self.c["buckets"]
        hosts = [f"{b}.{s}" for b in buckets.values() for s in (f"s3.{region}.amazonaws.com", "s3.amazonaws.com")]
        hosts += [f"s3.{region}.amazonaws.com", f"secretsmanager.{region}.amazonaws.com"]
        dbs = {k: d["address"] for k, d in self.c["databases"].items()}
        tls(self.work, hosts + list(dbs.values()))
        (self.work / "edge.json").write_text(json.dumps({
            "roles": self.roles(), "account": self.c["account"], "region": region, "buckets": buckets,
            "empty_secrets": list(self.c["smart_secrets"].values())}))
        for f in ("tools/contract/edge.py", "tools/checks/iam_eval.py"):
            shutil.copy(ROOT / f, self.work)
        base = json.loads((ROOT / "upstream.lock").read_text())["pinned"]["container_images"]["by_digest"]
        moto = next(x for x in (ROOT / "tools/requirements-dev.txt").read_text().splitlines() if x.startswith("moto"))
        subprocess.run(["docker", "build", "-q", "-t", EDGE_IMAGE, "-"], check=True, capture_output=True, text=True,
                       input=f"FROM python@{base['python:3.12-slim']}\nRUN pip install --no-cache-dir '{moto}'\n")
        docker("network", "create", "--internal", "--subnet", SUBNET, "--label", LABEL, NET)
        docker("run", "-d", "--name", "pdr-contract-edge", "--label", LABEL, "-p", "127.0.0.1::443",
               "-v", f"{self.work}:/r1:ro", "-v", f"{self.out}:/out", EDGE_IMAGE, "python", "/r1/edge.py")
        docker("network", "connect", "--ip", EDGE_IP, *(x for h in hosts for x in ("--alias", h)), NET, "pdr-contract-edge")
        self.port = docker("port", "pdr-contract-edge", "443").stdout.split(":")[-1].strip()
        (self.work / "pg_hba.conf").write_text("local all all trust\nhostssl all all all scram-sha-256\n")
        subprocess.run(["docker", "build", "-q", "-t", DB_IMAGE, "-"], check=True, capture_output=True, text=True,
                       input=f"FROM {RDS_IMAGE}\nRUN cd /tmp && apt-get update -qq && apt-get download -qq {WAL2JSON} "
                             "&& dpkg -x *.deb / && rm *.deb\n")
        for db, host in dbs.items():
            extra = (["-c", "wal_level=logical", "-c", "max_slot_wal_keep_size=1024"] if db == "legacy" else [])
            docker("run", "-d", "--name", f"pdr-contract-{db}", "--label", LABEL, "--network", NET, "--network-alias", host,
                   "--tmpfs", "/docker-entrypoint-initdb.d", "-e", "POSTGRES_PASSWORD=local", "-v", f"{self.work}:/r1:ro",
                   "--entrypoint", "sh", DB_IMAGE, "-c",
                   "cp /r1/tls/server.crt /r1/tls/server.key /r1/pg_hba.conf /tmp/ && chown postgres /tmp/server.* "
                   '/tmp/pg_hba.conf && chmod 600 /tmp/server.key && exec docker-entrypoint.sh postgres "$@"', "sh",
                   "-c", "ssl=on", "-c", "ssl_cert_file=/tmp/server.crt", "-c", "ssl_key_file=/tmp/server.key",
                   "-c", "hba_file=/tmp/pg_hba.conf", *extra)
        for db, d in self.c["databases"].items():
            self.master(db, d)
        self.wait(lambda: "ready" in docker("logs", "pdr-contract-edge").stdout, "the AWS stand-in")

    def wait(self, ready, what: str, seconds: int = 60) -> None:
        end = time.monotonic() + seconds
        while not ready():
            if time.monotonic() > end:
                raise SystemExit(f"{what} did not start: {docker('logs', 'pdr-contract-edge', check=False).stderr[-1500:]}")
            time.sleep(0.5)

    def master(self, db: str, d: dict) -> None:
        """RDS's master user: owns the database, replicates, is not a superuser."""
        name = f"pdr-contract-{db}"
        # the entrypoint's temporary server listens on the socket only: wait for the final one
        self.wait(lambda: docker("exec", name, "pg_isready", "-h", "127.0.0.1", check=False).returncode == 0, name)
        sql = (f"CREATE ROLE {d['username']} LOGIN REPLICATION CREATEDB CREATEROLE PASSWORD '{self.passwords[db]}';\n"
               f"GRANT pg_monitor, pg_signal_backend TO {d['username']};\n"
               f"CREATE DATABASE {d['name']} OWNER {d['username']};\n")
        docker("exec", "-i", name, "psql", "-U", "postgres", "-v", "ON_ERROR_STOP=1", "-q", input=sql)

    def session(self, role: str):
        """boto3 for the controller's own code, as a GitHub role, through the policy-enforcing edge."""
        import boto3

        s = boto3.Session("R1" + role.upper().replace("-", ""), "r1",  # access key ID, unused secret
                          region_name=self.c["region"])
        real = s.client
        s.client = lambda service, **kw: real(service, **{**kw, "endpoint_url": f"https://127.0.0.1:{self.port}",
                                                          "verify": str(self.work / "tls/ca.crt")})
        return s

    def inputs(self, cache: Path) -> None:
        """The deploy job's upload and the smoke job's check, by the controller's own code and roles."""
        files = campaign_inputs.lock()
        campaign_inputs.fetch(cache, files)
        bucket, dep = self.c["buckets"]["input"], self.c["deployment_id"]
        campaign_inputs.upload(self.session("github-deploy").client("s3"), bucket, dep, cache, files)
        self.check_inputs()

    def check_inputs(self) -> dict:
        return campaign_inputs.verify(self.session("github-run").client("s3"), self.c["buckets"]["input"],
                                      self.c["deployment_id"], campaign_inputs.lock())

    def faults(self) -> list[dict]:
        """Inputs missing, changed, or not configured: the smoke check stops the campaign before any
        task, and pdr-step alone stops before upstream's program starts."""
        s3 = self.session("github-deploy").client("s3")
        bucket, dep = self.c["buckets"]["input"], self.c["deployment_id"]
        jar = next(k for k, e in campaign_inputs.lock().items() if e["kind"] == "synthea")
        env = self.c["tasks"]["pipeline"]["containers"][0]["environment"]
        params = self.c["machines"]["prepare"]["States"]["Synthea"]["Parameters"]
        out = []

        def attempt(fault: str, controller: bool) -> None:
            stopped = None
            try:
                self.check_inputs()
            except campaign_inputs.InputError as exc:
                stopped = str(exc)
            with contextlib.suppress(H.TaskError):
                self.task(params, 120)
            log = (self.out / f"task-{len(self.tasks):02d}-synthea.log").read_text()
            code = self.tasks[-1]["exit_code"]
            out.append({"fault": fault, "stopped_before_any_task": stopped, "task_exit_code": code,
                        "upstream_started": "generate_synthea.sh" in log,
                        "passed": bool(stopped) == controller and code in (2, 3) and "generate_synthea.sh" not in log})
            print(json.dumps(out[-1]), flush=True)

        given = list(env)
        env[:] = [e for e in env if e["name"] != "PDR_INPUTS"]
        attempt("PDR_INPUTS not set", False)  # a wrong task definition, good files: only the task can see it
        env[:] = given
        s3.put_object(Bucket=bucket, Key=campaign_inputs.prefix(dep) + jar, Body=b"another file")
        attempt("checksum differs", True)
        s3.delete_object(Bucket=bucket, Key=campaign_inputs.prefix(dep) + jar)
        attempt("file missing", True)
        return out

    def environment(self) -> dict:
        """What is this run's alone: two independent runs share none of these identifiers."""
        out = {"network": docker("network", "inspect", NET, "--format", "{{.Id}}").stdout.strip()}
        for c in ("edge", *self.c["databases"]):
            out[f"container {c}"] = docker("inspect", f"pdr-contract-{c}", "--format", "{{.Id}}").stdout.strip()
        for db in self.c["databases"]:  # initdb gives every new cluster its own identifier
            out[f"database cluster {db}"] = docker("exec", f"pdr-contract-{db}", "psql", "-U", "postgres", "-Atc",
                                                   "SELECT system_identifier FROM pg_control_system()").stdout.strip()
        return out

    # --- one ECS task ----------------------------------------------------------------------------
    def secret(self, family: str, value_from: str) -> str:
        """What ECS injects: read with the task's execution role, a JSON key of an RDS secret."""
        arn, key = value_from.split(":::")[0], None
        parts = value_from.split(":")
        if len(parts) > 7:
            arn, key = ":".join(parts[:7]), parts[7]
        role = "execution" if self.c["tasks"][family]["execution_role_arn"].endswith("-task-exec") else f"exec-{family}"
        d = iam_eval.evaluate([self.c["policies"][role]], "secretsmanager:GetSecretValue", arn, {})
        if d.result != iam_eval.ALLOW:
            raise H.TaskError("States.TaskFailed", f"the execution role may not read {parts[6]}")
        for db, conf in self.c["databases"].items():
            if conf["secret_arn"] == arn:
                return {"username": conf["username"], "password": self.passwords[db]}[key]
        raise H.TaskError("States.TaskFailed", f"{parts[6]} has no value")

    def task(self, params: dict, timeout: float) -> dict:
        family = self.families[params["TaskDefinition"]]
        td = self.c["tasks"][family]
        if len(td["containers"]) != 1:
            raise SystemExit(f"{family}: families with an init container are not run here")
        cd = td["containers"][0]
        override = next(o for o in params["Overrides"]["ContainerOverrides"] if o["Name"] == cd["name"])
        n = len(self.tasks) + 1
        name = f"pdr-contract-task-{n}"
        env = {e["name"]: e["value"] for e in cd.get("environment", [])}
        env.update({s["name"]: self.secret(family, s["valueFrom"]) for s in cd.get("secrets", [])})
        env.update({"AWS_REGION": self.c["region"], "AWS_DEFAULT_REGION": self.c["region"],  # Fargate's own
                    "AWS_EXECUTION_ENV": "AWS_ECS_FARGATE",
                    "AWS_CONTAINER_CREDENTIALS_RELATIVE_URI": f"/creds/task-{family}",
                    "ECS_CONTAINER_METADATA_URI_V4": f"http://{EDGE_IP}/v4/r1"})
        ca = self.work / "tls/ca.crt"
        args = ["run", "--name", name, "--label", LABEL, "--network", NET, "--cpus", str(int(td["cpu"]) // 1024),
                "--memory", self.memory, "--stop-timeout", str(cd["stopTimeout"]), "--security-opt", "no-new-privileges"]
        args += [x for k in sorted(env) for x in ("-e", k)]
        args += [x for p in ("/etc/ssl/certs/ca-certificates.crt",
                             "/usr/local/lib/python3.12/site-packages/certifi/cacert.pem") for x in ("-v", f"{ca}:{p}:ro")]
        args += isolation(cd)
        declared = [m["containerPath"] for m in cd["mountPoints"]]
        args += [x for p in declared for x in ("-v", p)]
        if self.key_volumes == "root":  # the image's VOLUMEs the task does not declare, as an empty root-owned volume
            args += [x for d in ("keys", "gateway") for x in (
                "--mount", f"type=tmpfs,destination=/opt/upstream/data/fhir_auth/{d},tmpfs-mode=0755")]
        started = time.monotonic()
        try:
            r = subprocess.run(["docker", *args, self.image, *override["Command"]], env={**os.environ, **env},
                               capture_output=True, text=True, timeout=timeout)
            code = r.returncode
        except subprocess.TimeoutExpired:
            docker("stop", name, check=False)
            code, r = 124, docker("logs", name, check=False)
        log = r.stdout + r.stderr
        for value in self.passwords.values():
            if value in log:
                raise SystemExit(f"{name}: a password is in the task's log")
        (self.out / f"task-{n:02d}-{override['Command'][0]}.log").write_text(log)
        self.lines += log.splitlines()
        diff = [x for x in docker("diff", name).stdout.splitlines()
                if not x.startswith(("A /scratch", "C /etc", "C /usr", "C /opt")) or x.startswith("A /opt")]
        docker("rm", "-f", "-v", name)
        rec = {"n": n, "family": family, "command": override["Command"], "exit_code": code,
               "seconds": round(time.monotonic() - started, 1), "root_filesystem_changes": diff}
        self.tasks.append(rec)
        print(json.dumps(rec), flush=True)
        if code == 124:
            raise H.TaskError("States.Timeout", "timed out")
        if code:
            raise H.TaskError("States.TaskFailed", f"exit {code}")
        return {"Containers": [{"ExitCode": 0}]}

    def machine(self, name: str, payload: dict) -> H.Execution:
        run = self

        class Local(H.Harness):
            def _call(self, resource, params, timeout, context):
                if resource.endswith("ecs:runTask.sync"):
                    return run.task(params, timeout)
                return super()._call(resource, params, timeout, context)

        return Local(H.Backends(run_task=lambda c, t: 1, sleep=lambda s: None)).start(name, self.c["machines"][name], payload)


def tool_versions() -> dict:
    """What renders, drives and stands in; the workload's own tools are fixed by the image ID."""
    terraform = subprocess.run([render.iam_render.terraform(), "version", "-json"], capture_output=True, text=True, check=True)
    return {"python": platform.python_version(), "terraform": json.loads(terraform.stdout)["terraform_version"],
            "docker": docker("version", "--format", "{{.Server.Version}}").stdout.strip(),
            **{p: metadata.version(p) for p in ("boto3", "botocore", "moto")}}


def provenance() -> dict:
    """The fixed conditions of a run that its image ID and contract do not already say."""
    sha = lambda p: hashlib.sha256((ROOT / p).read_bytes()).hexdigest()
    pin = json.loads((ROOT / "upstream.lock").read_text())["pinned"]
    status = subprocess.run(["git", "status", "--porcelain", "--untracked-files=no"], cwd=ROOT, capture_output=True, text=True)
    return {"upstream": f"{pin['tag']} {pin['commit']}", "upstream.lock sha256": sha("upstream.lock"),
            "tree": "clean" if status.returncode == 0 and not status.stdout.strip() else "modified",
            **{f"input {k}": e["sha256"] for k, e in sorted(campaign_inputs.lock().items())},
            "inputs lock sha256": sha("tools/inputs/campaign-inputs.lock.json"),
            "PostgreSQL stand-in": RDS_IMAGE, "wal2json": WAL2JSON,
            **{f"tool {k}": v for k, v in tool_versions().items()}}


def commit() -> str:
    return subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip()


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--out", type=Path, required=True, help="a new directory")
    ap.add_argument("--image", default="pdr-pipeline:local")
    ap.add_argument("--memory", default="12g")
    ap.add_argument("--machines", nargs="+", help="default: the C1 workload, in the controller's order")
    ap.add_argument("--inputs-cache", type=Path, default=ROOT / ".inputs-campaign", help="downloaded inputs, checked and reused")
    ap.add_argument("--faults", action="store_true", help="the negative cases of the inputs instead of the workload")
    ap.add_argument("--key-volumes", choices=("image", "root"), default="image",
                    help="the key VOLUMEs a task does not declare: with the image's owner, or root's")
    args = ap.parse_args(argv)
    args.out = args.out.resolve()
    args.out.mkdir(parents=True)
    workload = [(m, p) for m, p in K.SPECS["C1-smoke"].workload if not args.machines or m in args.machines]
    contract = render.render()
    (args.out / "contract.json").write_text(json.dumps(contract, indent=1, sort_keys=True) + "\n")
    result = {"schema": "pdr-contract-run/1", "class": "simulated", "started_at": dt.datetime.now(dt.UTC).isoformat(),
              "commit": commit(),
              "image_id": docker("image", "inspect", args.image, "--format", "{{.Id}}").stdout.strip(),
              "memory": args.memory, "key_volumes": args.key_volumes, "provenance": provenance(), "machines": []}
    result["passed"] = False
    save = lambda: (args.out / "result.json").write_text(json.dumps(result, indent=1) + "\n")
    save()  # whatever happens next, the run's identity is kept
    cleanup()
    run = None
    try:
        with tempfile.TemporaryDirectory(prefix="pdr-contract-") as tmp:
            run = Run(contract, args.image, args.out, Path(tmp), args.memory, args.key_volumes)
            try:
                run.start()
                result["environment"] = run.environment()
                run.inputs(args.inputs_cache)
                if args.faults:
                    result["faults"] = run.faults()
                    workload = []
                for name, payload in workload:
                    ex = run.machine(name, payload)
                    result["machines"].append({"machine": name, "status": ex.status, "error": ex.error})
                    print(json.dumps(result["machines"][-1]), flush=True)
                    if ex.status != "SUCCEEDED":
                        break
            finally:
                with contextlib.suppress(Exception):
                    (args.out / "edge.log").write_text(docker("logs", "pdr-contract-edge").stderr[-20000:])
                cleanup()
        result["passed"] = (len(result["machines"]) == len(workload) and all(m["status"] == "SUCCEEDED" for m in result["machines"])
                            and all(f["passed"] for f in result.get("faults", [])))
    except BaseException as exc:  # recorded, then raised again: a partial run is evidence too
        text = f"{type(exc).__name__}: {exc}"
        for value in run.passwords.values() if run else ():
            text = text.replace(value, "<password>")
        result["stopped_by"] = text[:2000]
        raise
    finally:
        requests = args.out / "requests.jsonl"
        calls = [json.loads(x) for x in requests.read_text().splitlines()] if requests.is_file() else []
        used = sorted({(c["role"] or "unsigned", a) for c in calls for a, _ in c["calls"]})
        result.update(tasks=run.tasks if run else [], steps=collector.parse_step_lines(run.lines if run else []),
                      finished_at=dt.datetime.now(dt.UTC).isoformat(),
                      aws_calls={"requests": len(calls), "denied": sum(not c["allowed"] for c in calls), "actions_by_role": used})
        save()
    print(json.dumps({k: result[k] for k in ("passed", "machines", "aws_calls")}))
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
