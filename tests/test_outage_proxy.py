"""The Provider Access outage proxy (A-52, D-66): forwarding, the cut, the recovery, the control socket.

In process, against a counting upstream on loopback: the cut must close a connection already
open (both sides) and keep a new one from reaching the upstream; `open` must restore forwarding
with the upstream untouched. Standard library only.
"""

from __future__ import annotations

import asyncio
import os
import stat
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "adapters"))

from pdr_adapters import outage_proxy as P


class Upstream:
    """An echo server that counts the connections that reach it and notices when one is closed."""

    def __init__(self):
        self.accepted = 0
        self.closed = 0
        self.server = None
        self.port = None

    async def handle(self, reader, writer):
        self.accepted += 1
        try:
            while data := await reader.read(1024):
                writer.write(data)
                await writer.drain()
        except ConnectionError:
            pass
        finally:
            self.closed += 1
            writer.close()

    async def start(self):
        self.server = await asyncio.start_server(self.handle, "127.0.0.1", 0)
        self.port = self.server.sockets[0].getsockname()[1]


class ProxyTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.up = Upstream()
        await self.up.start()
        self.tmp = tempfile.TemporaryDirectory()
        self.sock = Path(self.tmp.name) / "ctl" / "control.sock"
        self.task = asyncio.create_task(P.serve(("127.0.0.1", 0), ("127.0.0.1", self.up.port), self.sock))
        for _ in range(200):
            if self.sock.exists():
                break
            await asyncio.sleep(0.01)
        self.port = int((await self.ctl("status"))["listen"].rsplit(":", 1)[1])

    async def asyncTearDown(self):
        self.task.cancel()
        with __import__("contextlib").suppress(asyncio.CancelledError):
            await self.task
        self.up.server.close()
        self.tmp.cleanup()

    async def ctl(self, verb):
        return await asyncio.to_thread(P.command, str(self.sock), verb)

    async def roundtrip(self, reader, writer, data=b"GET /fhir/metadata\r\n"):
        writer.write(data)
        await writer.drain()
        return await asyncio.wait_for(reader.readexactly(len(data)), 5)

    async def connect(self):
        return await asyncio.open_connection("127.0.0.1", self.port)

    async def wait_for(self, condition, seconds=5):
        for _ in range(int(seconds * 100)):
            if condition():
                return True
            await asyncio.sleep(0.01)
        return False

    async def test_forwards_byte_for_byte(self):
        r, w = await self.connect()
        self.assertEqual(await self.roundtrip(r, w), b"GET /fhir/metadata\r\n")
        payload = os.urandom(200_000)
        w.write(payload)
        await w.drain()
        self.assertEqual(await asyncio.wait_for(r.readexactly(len(payload)), 5), payload)
        w.close()

    async def test_cut_closes_an_open_connection_and_keeps_new_ones_from_the_upstream(self):
        r, w = await self.connect()
        await self.roundtrip(r, w)
        self.assertEqual(self.up.accepted, 1)
        answer = await self.ctl("cut")
        self.assertEqual((answer["state"], answer["closed"]), ("cut", 1))
        # the connection already open is closed on the client's side ...
        with self.assertRaises((ConnectionError, asyncio.IncompleteReadError)):
            await self.roundtrip(r, w)
        # ... and on the upstream's
        self.assertTrue(await self.wait_for(lambda: self.up.closed == 1))
        # a new connection is refused and never reaches the upstream
        for _ in range(3):
            with self.assertRaises(ConnectionRefusedError):
                await self.connect()
        await asyncio.sleep(0.1)
        status = await self.ctl("status")
        self.assertEqual(self.up.accepted, 1)
        self.assertEqual((status["upstream_connections"], status["upstream_connections_while_cut"]), (1, 0))

    async def test_open_restores_with_the_same_upstream(self):
        await self.ctl("cut")
        answer = await self.ctl("open")
        self.assertEqual(answer["state"], "open")
        r, w = await self.connect()
        self.assertEqual(await self.roundtrip(r, w), b"GET /fhir/metadata\r\n")
        status = await self.ctl("status")
        self.assertEqual((status["cuts"], status["opens"], self.up.accepted), (1, 1, 1))
        w.close()

    async def test_switches_are_idempotent(self):
        for verb, state in (("open", "open"), ("cut", "cut"), ("cut", "cut"), ("open", "open"), ("open", "open")):
            self.assertEqual((await self.ctl(verb))["state"], state)
        status = await self.ctl("status")
        self.assertEqual((status["cuts"], status["opens"]), (1, 1))

    async def test_control_socket_only_for_the_proxys_user(self):
        self.assertEqual(stat.S_IMODE(self.sock.stat().st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(self.sock.parent.stat().st_mode), 0o700)
        self.assertEqual(self.sock.stat().st_uid, os.getuid())
        with mock.patch.object(P, "peer_uid", return_value=os.getuid() + 1), self.assertRaises(PermissionError):
            await self.ctl("cut")
        self.assertEqual((await self.ctl("status"))["state"], "open")  # nothing switched

    async def test_unknown_command_refused(self):
        with self.assertRaises(ValueError):
            await asyncio.to_thread(P.command, str(self.sock), "restart")


class ControlDirTest(unittest.TestCase):
    def test_loose_directory_tightened_and_foreign_one_refused(self):
        with tempfile.TemporaryDirectory() as t:
            d = Path(t) / "ctl"
            d.mkdir(mode=0o755)
            P.secure_control_dir(d)
            self.assertEqual(stat.S_IMODE(d.stat().st_mode), 0o700)
            with mock.patch.object(P.os, "getuid", return_value=d.stat().st_uid + 1), self.assertRaises(SystemExit):
                P.secure_control_dir(d)


if __name__ == "__main__":
    unittest.main()


def load(name: str, path: Path):
    import importlib.util
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class WiringTest(unittest.TestCase):
    def test_compose_proxy_image_is_the_locked_python(self):
        import json
        lock = json.loads((ROOT / "upstream.lock").read_text())["pinned"]["container_images"]["by_digest"]
        text = (ROOT / "tools" / "equivalence" / "compose.outage-proxy.yml").read_text()
        self.assertIn(f"image: python:3.12-slim@{lock['python:3.12-slim']}", text)
        self.assertNotIn("privileged", text)

    def test_run_around_hooks_bracket_the_step_and_fail_the_run(self):
        import json
        run = load("eq_run", ROOT / "tools" / "equivalence" / "run.py")
        with tempfile.TemporaryDirectory() as t:
            t = Path(t)
            log = t / "hook.log"
            hook = t / "hook.sh"
            hook.write_text(f'#!/bin/sh\necho "$1" >> {log}\n[ "$1" = before ]\n')
            hook.chmod(0o755)
            with mock.patch.object(run, "command", return_value=["true"]):
                rc = run.main(["adapted", "--upstream", str(t), "--out", str(t / "out"), "--steps", "a", "fhir-failure-check",
                               "--around", f"fhir-failure-check={hook}"])
            self.assertEqual(log.read_text().split(), ["before", "after"])
            hooks = json.loads((t / "out" / "hooks.json").read_text())
            self.assertEqual([(h["phase"], h["exit"]) for h in hooks], [("before", 0), ("after", 1)])
            steps = json.loads((t / "out" / "steps.json").read_text())["steps"]
            self.assertEqual([s["step"] for s in steps], ["a", "fhir-failure-check"])  # hooks are not steps
            self.assertEqual(rc, 1)


class DrillTest(unittest.TestCase):
    def test_after_without_before_is_missing_evidence(self):
        drill = load("outage_drill", ROOT / "tools" / "outage" / "drill.py")
        with tempfile.TemporaryDirectory() as t:
            self.assertEqual(drill.main(["after", "--out", t]), 1)

    def test_unchanged_requires_the_same_server_and_counts(self):
        drill = load("outage_drill", ROOT / "tools" / "outage" / "drill.py")
        h = {"id": "c", "started_at": "t0", "restart_count": 0, "running": True}
        a = {"hapi": h, "counts": {"Patient": 3}}
        self.assertTrue(drill.unchanged(a, {"hapi": dict(h), "counts": {"Patient": 3}})["passed"])
        self.assertFalse(drill.unchanged(a, {"hapi": dict(h, started_at="t1"), "counts": {"Patient": 3}})["passed"])
        self.assertFalse(drill.unchanged(a, {"hapi": dict(h), "counts": {"Patient": 0}})["passed"])
        self.assertFalse(drill.unchanged({"hapi": h, "counts": {"Patient": 0}}, {"hapi": h, "counts": {"Patient": 0}})["passed"])
