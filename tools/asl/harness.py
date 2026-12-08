#!/usr/bin/env python3
"""Local interpreter of the Amazon States Language subset this project uses (D-30, ADR 0003).

It runs the committed definitions in infra/state-machines/ against local backends, so the order,
retries, timeouts, the single-run guard and the dbt build lock are tested without AWS. It is not
the Step Functions service: the semantics implemented here are listed below and anything outside
them is refused, both here and by tools/checks/check_repo.py (SUBSET), so a definition cannot
rely on behaviour the harness does not test.

  States     Task, Choice, Succeed, Fail, Pass
  Task       Resource, Parameters (".$" paths, intrinsics), ResultSelector, ResultPath (null or
             $.field), TimeoutSeconds, Retry (ErrorEquals, IntervalSeconds, MaxAttempts,
             BackoffRate), Catch (ErrorEquals, Next, ResultPath), Next/End
  Choice     Variable with NumericGreaterThan, NumericEquals, StringEquals, BooleanEquals; Default
  Paths      $, $.a.b, $$.StateMachine.Id, $$.Execution.Id
  Intrinsics States.ArrayLength, States.Array, States.Format
  Resources  arn:aws:states:::ecs:runTask.sync   -> run_task(command, timeout)
             arn:aws:states:::lambda:invoke      -> invoke(function, payload, timeout)
             arn:aws:states:::aws-sdk:sfn:listExecutions -> this harness's running executions
  Errors     States.TaskFailed (non-zero exit or exception), States.Timeout, States.ALL

Placeholders ("${name}") in the definitions are substituted from a mapping before parsing, as
Terraform's templatefile does at deploy time.

    python tools/asl/harness.py infra/state-machines/legacy-cdc-refresh.asl.json \
        --set cluster=local ... --input '{}'      (runs pdr-step locally for each ECS task)
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import threading
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

STATE_TYPES = {"Task", "Choice", "Succeed", "Fail", "Pass"}
RESOURCES = {"arn:aws:states:::ecs:runTask.sync", "arn:aws:states:::lambda:invoke",
             "arn:aws:states:::aws-sdk:sfn:listExecutions"}
INTRINSICS = {"States.ArrayLength", "States.Array", "States.Format"}
CHOICE_OPERATORS = {"NumericGreaterThan", "NumericEquals", "StringEquals", "BooleanEquals"}
STATE_FIELDS = {
    "Task": {"Type", "Comment", "Resource", "Parameters", "ResultSelector", "ResultPath", "TimeoutSeconds",
             "Retry", "Catch", "Next", "End"},
    "Choice": {"Type", "Comment", "Choices", "Default"},
    "Succeed": {"Type", "Comment"},
    "Fail": {"Type", "Comment", "Error", "Cause"},
    "Pass": {"Type", "Comment", "Result", "ResultPath", "Next", "End"},
}


class TaskError(Exception):
    def __init__(self, error: str, cause: str = ""):
        super().__init__(f"{error}: {cause}")
        self.error, self.cause = error, cause


def subset_findings(definition: dict) -> list[str]:
    """What in a definition is outside the subset (used by check_repo.py)."""
    out = []
    text = json.dumps(definition)
    for name in set(re.findall(r"States\.[A-Za-z]+(?=\()", text)) - INTRINSICS:
        out.append(f"intrinsic {name} not supported by the harness")
    for name, state in definition.get("States", {}).items():
        kind = state.get("Type")
        if kind not in STATE_TYPES:
            out.append(f"{name}: state type {kind} not supported by the harness")
            continue
        for extra in set(state) - STATE_FIELDS[kind]:
            out.append(f"{name}: field {extra} not supported by the harness")
        if kind == "Task" and state.get("Resource") not in RESOURCES:
            out.append(f"{name}: resource {state.get('Resource')} not supported by the harness")
        if kind == "Choice":
            for choice in state.get("Choices", []):
                ops = set(choice) - {"Variable", "Next"}
                if not ops <= CHOICE_OPERATORS or len(ops) != 1:
                    out.append(f"{name}: choice rule {sorted(ops)} not supported by the harness")
    return out


def substitute(text: str, values: dict[str, str]) -> str:
    missing = sorted(set(re.findall(r"\$\{([a-z_]+)\}", text)) - set(values))
    if missing:
        raise KeyError(f"placeholders without a value: {missing}")
    return re.sub(r"\$\{([a-z_]+)\}", lambda m: values[m.group(1)], text)


# --- Paths and intrinsics -----------------------------------------------------------------------

def get_path(path: str, data: Any, context: dict) -> Any:
    root, rest = (context, path[2:]) if path.startswith("$$") else (data, path[1:])
    for part in filter(None, rest.split(".")):
        root = root[part]
    return root


def split_args(text: str) -> list[str]:
    args, depth, quote, cur = [], 0, False, ""
    for ch in text:
        if ch == "'" and depth == 0:
            quote = not quote
        if ch == "(" and not quote:
            depth += 1
        if ch == ")" and not quote:
            depth -= 1
        if ch == "," and depth == 0 and not quote:
            args.append(cur.strip())
            cur = ""
        else:
            cur += ch
    if cur.strip():
        args.append(cur.strip())
    return args


def evaluate(expr: str, data: Any, context: dict) -> Any:
    expr = expr.strip()
    if expr.startswith("'") and expr.endswith("'"):
        return expr[1:-1]
    if expr.startswith("$"):
        return get_path(expr, data, context)
    m = re.fullmatch(r"(States\.[A-Za-z]+)\((.*)\)", expr, re.S)
    if not m or m.group(1) not in INTRINSICS:
        raise ValueError(f"unsupported expression {expr}")
    args = [evaluate(a, data, context) for a in split_args(m.group(2))]
    if m.group(1) == "States.ArrayLength":
        return len(args[0])
    if m.group(1) == "States.Array":
        return list(args)
    fmt, *values = args
    for value in values:
        fmt = fmt.replace("{}", str(value), 1)
    return fmt


def resolve(params: Any, data: Any, context: dict) -> Any:
    if isinstance(params, dict):
        out = {}
        for k, v in params.items():
            if k.endswith(".$"):
                out[k[:-2]] = evaluate(v, data, context)
            else:
                out[k] = resolve(v, data, context)
        return out
    if isinstance(params, list):
        return [resolve(v, data, context) for v in params]
    return params


def set_result(data: Any, path: str | None, result: Any) -> Any:
    if path is None:
        return data
    if path == "$":
        return result
    out = json.loads(json.dumps(data)) if isinstance(data, dict) else {}
    keys = path[2:].split(".")
    cur = out
    for k in keys[:-1]:
        cur = cur.setdefault(k, {})
    cur[keys[-1]] = result
    return out


# --- Execution ---------------------------------------------------------------------------------

@dataclass
class Backends:
    run_task: Callable[[list[str], float], int]
    invoke: Callable[[str, dict, float], Any] = lambda f, p, t: {}
    sleep: Callable[[float], None] = time.sleep


@dataclass
class Execution:
    name: str
    status: str = "RUNNING"
    history: list[dict] = field(default_factory=list)
    output: Any = None
    error: str | None = None


class Harness:
    """Runs definitions; keeps the registry of running executions per state machine."""

    def __init__(self, backends: Backends):
        self.backends = backends
        self.running: dict[str, set[str]] = {}
        self.lock = threading.Lock()

    def start(self, machine: str, definition: dict, payload: Any = None) -> Execution:
        problems = subset_findings(definition)
        if problems:
            raise ValueError("; ".join(problems))
        ex = Execution(name=str(uuid.uuid4()))
        context = {"StateMachine": {"Id": machine}, "Execution": {"Id": ex.name}}
        with self.lock:
            self.running.setdefault(machine, set()).add(ex.name)
        try:
            self._run(definition, payload if payload is not None else {}, context, ex)
        finally:
            with self.lock:
                self.running[machine].discard(ex.name)
        return ex

    def _run(self, definition: dict, data: Any, context: dict, ex: Execution) -> None:
        deadline = time.monotonic() + definition["TimeoutSeconds"]
        name = definition["StartAt"]
        while True:
            if time.monotonic() > deadline:
                ex.status, ex.error = "TIMED_OUT", "States.Timeout"
                return
            state = definition["States"][name]
            kind = state["Type"]
            ex.history.append({"state": name, "type": kind})
            if kind == "Succeed":
                ex.status, ex.output = "SUCCEEDED", data
                return
            if kind == "Fail":
                ex.status, ex.error = "FAILED", state.get("Error", "States.Fail")
                return
            if kind == "Pass":
                data = set_result(data, state.get("ResultPath", "$"), state.get("Result", data))
            elif kind == "Choice":
                name = self._choose(state, data, context)
                continue
            elif kind == "Task":
                try:
                    data = self._task(name, state, data, context, ex)
                except TaskError as err:
                    catcher = next((c for c in state.get("Catch", []) if matches(c["ErrorEquals"], err.error)), None)
                    if catcher is None:
                        ex.status, ex.error = "FAILED", err.error
                        ex.history.append({"state": name, "failed": err.error, "cause": err.cause})
                        return
                    data = set_result(data, catcher.get("ResultPath", "$"), {"Error": err.error, "Cause": err.cause})
                    name = catcher["Next"]
                    continue
            if state.get("End"):
                ex.status, ex.output = "SUCCEEDED", data
                return
            name = state["Next"]

    def _choose(self, state: dict, data: Any, context: dict) -> str:
        for rule in state["Choices"]:
            value = get_path(rule["Variable"], data, context)
            (op, expected), = ((k, v) for k, v in rule.items() if k in CHOICE_OPERATORS)
            ok = {"NumericGreaterThan": lambda: value > expected, "NumericEquals": lambda: value == expected,
                  "StringEquals": lambda: value == expected, "BooleanEquals": lambda: value is expected}[op]()
            if ok:
                return rule["Next"]
        return state["Default"]

    def _task(self, name: str, state: dict, data: Any, context: dict, ex: Execution) -> Any:
        params = resolve(state.get("Parameters", {}), data, context)
        retries = state.get("Retry", [])
        attempts: dict[int, int] = {}
        while True:
            try:
                result = self._call(state["Resource"], params, state["TimeoutSeconds"], context)
                ex.history.append({"state": name, "succeeded": True})
                break
            except TaskError as err:
                ex.history.append({"state": name, "attempt_failed": err.error})
                idx = next((i for i, r in enumerate(retries) if matches(r["ErrorEquals"], err.error)), None)
                if idx is None or attempts.get(idx, 0) >= retries[idx].get("MaxAttempts", 3):
                    raise
                rule = retries[idx]
                n = attempts.get(idx, 0)
                attempts[idx] = n + 1
                self.backends.sleep(rule.get("IntervalSeconds", 1) * rule.get("BackoffRate", 2.0) ** n)
        if "ResultSelector" in state:
            result = resolve(state["ResultSelector"], result, context)
        return set_result(data, state.get("ResultPath", "$"), result)

    def _call(self, resource: str, params: dict, timeout: float, context: dict) -> Any:
        if resource.endswith("ecs:runTask.sync"):
            command = params["Overrides"]["ContainerOverrides"][0]["Command"]
            code = self.backends.run_task(command, timeout)
            if code == 124:
                raise TaskError("States.Timeout", f"{command} exceeded {timeout} s")
            if code != 0:
                raise TaskError("States.TaskFailed", f"{command} exited {code}")
            return {"Containers": [{"ExitCode": 0}]}
        if resource.endswith("lambda:invoke"):
            try:
                return {"Payload": self.backends.invoke(params["FunctionName"], params.get("Payload", {}), timeout)}
            except TaskError:
                raise
            except Exception as exc:  # noqa: BLE001 - a function error fails the task
                raise TaskError("States.TaskFailed", f"{type(exc).__name__}: {exc}") from exc
        if resource.endswith("aws-sdk:sfn:listExecutions"):
            with self.lock:
                running = sorted(self.running.get(params["StateMachineArn"], ()))
            return {"Executions": [{"ExecutionArn": r} for r in running[: params.get("MaxResults", 100)]]}
        raise TaskError("States.TaskFailed", f"resource {resource} not supported")


def matches(errors: list[str], error: str) -> bool:
    return "States.ALL" in errors or error in errors


def load(path: Path, values: dict[str, str]) -> dict:
    return json.loads(substitute(path.read_text(), values))


def pdr_step_runner(command: list[str], timeout: float) -> int:
    """ECS RunTask locally: pdr-step with the task's command; the task timeout kills it (124)."""
    try:
        return subprocess.run([str(Path(__file__).resolve().parents[2] / "adapters" / "bin" / "pdr-step"),
                               *command], timeout=timeout).returncode
    except subprocess.TimeoutExpired:
        return 124


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("definition", type=Path)
    ap.add_argument("--set", action="append", default=[], help="placeholder=value")
    ap.add_argument("--input", default="{}")
    args = ap.parse_args(argv)
    values = dict(s.split("=", 1) for s in args.set)
    harness = Harness(Backends(run_task=pdr_step_runner))
    ex = harness.start(args.definition.stem, load(args.definition, values), json.loads(args.input))
    print(json.dumps({"status": ex.status, "error": ex.error, "history": ex.history}, indent=2))
    return 0 if ex.status == "SUCCEEDED" else 1


if __name__ == "__main__":
    sys.exit(main())
