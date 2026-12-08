"""TCP proxy between the Provider Access gateway and its HAPI server, test profile only (A-52, D-65, D-66).

Upstream's failure check (v3.7.0 item 9.4) takes the Provider Access FHIR server out of the
gateway's reach without restarting it (HAPI keeps its data in memory, H2). On the API task the
gateway reaches HAPI on localhost, which nothing can cut; in the test profile the gateway is
pointed at this proxy instead, and the docker shim turns upstream's `docker network disconnect`
and `connect` into `cut` and `open` here. It shows the application's reaction to an unreachable
server; it does not prove a network failure on AWS.

  open  forward every connection to the upstream server, byte for byte
  cut   close every established connection at once (both sides reset) and stop listening, so a
        new connection is refused and never reaches the server; HAPI itself is not touched

Control: a Unix socket in a directory owned by the proxy's user with mode 0700, the socket mode
0600, and every control connection's peer checked (SO_PEERCRED) to run as that same user: only
the proxy and the test runner, which runs as the same user, can switch it. One command per
connection, `cut`, `open` or `status`; the answer is one JSON line. Standard library only: the
same file runs in the API image and in the local test profile.

    python -I outage_proxy.py --listen 127.0.0.1:8099 --upstream 127.0.0.1:8080 --control /run/pdr-outage/control.sock
"""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import datetime as dt
import json
import os
import socket
import stat
import struct
import sys
from pathlib import Path

COMMANDS = ("cut", "open", "status")


def now() -> str:
    return dt.datetime.now(dt.UTC).isoformat(timespec="milliseconds")


def host_port(value: str) -> tuple[str, int]:
    host, _, port = value.rpartition(":")
    if not host or not port.isdigit():
        raise argparse.ArgumentTypeError(f"expected HOST:PORT, got {value!r}")
    return host, int(port)


def peer_uid(sock: socket.socket) -> int:
    creds = sock.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, struct.calcsize("3i"))
    return struct.unpack("3i", creds)[1]


def secure_control_dir(path: Path) -> None:
    """The control socket's directory: created if needed, owned by this user, mode 0700."""
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    st = path.stat()
    if st.st_uid != os.getuid():
        raise SystemExit(f"{path}: owned by uid {st.st_uid}, not this proxy's ({os.getuid()})")
    if stat.S_IMODE(st.st_mode) != 0o700:
        os.chmod(path, 0o700)


class Proxy:
    def __init__(self, listen: tuple[str, int], upstream: tuple[str, int]):
        self.listen, self.upstream = listen, upstream
        self.server: asyncio.base_events.Server | None = None
        self.pairs: set[tuple[asyncio.StreamWriter, asyncio.StreamWriter | None]] = set()
        self.state = "stopped"
        self.counters = {"accepted": 0, "upstream_connections": 0, "closed_at_cut": 0, "cuts": 0, "opens": 0,
                         "upstream_connections_while_cut": 0}
        self.changed_at = now()

    def event(self, **fields) -> None:
        print(json.dumps({"at": now(), **fields}), flush=True)

    async def start(self) -> None:
        self.server = await asyncio.start_server(self.client, *self.listen, reuse_address=True)
        if self.listen[1] == 0:  # an ephemeral port (tests): keep it, so `open` listens there again
            self.listen = (self.listen[0], self.server.sockets[0].getsockname()[1])
        self.state = "open"

    async def client(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        if self.state != "open":  # accepted in the instant of a cut: dropped, never forwarded
            writer.transport.abort()
            return
        self.counters["accepted"] += 1
        pair = [writer, None]
        key = None
        try:
            up_reader, up_writer = await asyncio.open_connection(*self.upstream)
        except OSError as exc:
            self.event(event="upstream-unreachable", error=str(exc))
            writer.transport.abort()
            return
        if self.state != "open":
            self.counters["upstream_connections_while_cut"] += 1  # must stay 0: reported, never hidden
        self.counters["upstream_connections"] += 1
        pair[1] = up_writer
        key = (writer, up_writer)
        self.pairs.add(key)
        try:
            await asyncio.gather(self.pipe(reader, up_writer), self.pipe(up_reader, writer))
        finally:
            self.pairs.discard(key)
            for w in (writer, up_writer):
                w.transport.abort()

    @staticmethod
    async def pipe(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            while data := await reader.read(65536):
                writer.write(data)
                await writer.drain()
            if writer.can_write_eof():
                writer.write_eof()
        except (ConnectionError, OSError):
            writer.transport.abort()

    async def cut(self) -> dict:
        closed = 0
        if self.state == "open":
            self.state = "cut"
            self.server.close()  # stop listening: a new connection is refused by the kernel
            for client, upstream in list(self.pairs):
                client.transport.abort()
                if upstream is not None:
                    upstream.transport.abort()
                closed += 1
            self.pairs.clear()
            self.counters["closed_at_cut"] += closed
            self.counters["cuts"] += 1
            self.changed_at = now()
        self.event(event="cut", closed=closed)
        return {"closed": closed}

    async def open(self) -> dict:
        if self.state == "cut":
            await self.start()
            self.counters["opens"] += 1
            self.changed_at = now()
        self.event(event="open")
        return {}

    def status(self) -> dict:
        return {"state": self.state, "since": self.changed_at, "active": len(self.pairs),
                "listen": f"{self.listen[0]}:{self.listen[1]}", "upstream": f"{self.upstream[0]}:{self.upstream[1]}",
                **self.counters}

    async def control(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        sock = writer.get_extra_info("socket")
        try:
            uid = peer_uid(sock)
            if uid != os.getuid():
                self.event(event="control-refused", peer_uid=uid)
                writer.write(json.dumps({"error": "refused: not the proxy's user"}).encode() + b"\n")
                return
            command = (await asyncio.wait_for(reader.readline(), 10)).decode().strip()
            if command not in COMMANDS:
                writer.write(json.dumps({"error": f"unknown command {command!r}"}).encode() + b"\n")
                return
            extra = await self.cut() if command == "cut" else await self.open() if command == "open" else {}
            writer.write(json.dumps({**self.status(), **extra}).encode() + b"\n")
        finally:
            with contextlib.suppress(Exception):
                await writer.drain()
            writer.close()


async def serve(listen, upstream, control: Path) -> None:
    secure_control_dir(control.parent)
    with contextlib.suppress(FileNotFoundError):
        control.unlink()
    proxy = Proxy(listen, upstream)
    await proxy.start()
    old = os.umask(0o177)
    try:
        ctl = await asyncio.start_unix_server(proxy.control, path=str(control))
    finally:
        os.umask(old)
    os.chmod(control, 0o600)
    proxy.event(event="ready", **proxy.status(), control=str(control))
    async with ctl:
        await ctl.serve_forever()


def command(path: str, verb: str, timeout: float = 15) -> dict:
    """Send one control command (the shim's and the drill's client)."""
    if verb not in COMMANDS:
        raise ValueError(verb)
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
        s.settimeout(timeout)
        s.connect(path)
        s.sendall(verb.encode() + b"\n")
        data = b""
        while not data.endswith(b"\n"):
            chunk = s.recv(65536)
            if not chunk:
                break
            data += chunk
    answer = json.loads(data or b"{}")
    if "error" in answer:
        raise PermissionError(answer["error"]) if "refused" in answer["error"] else ValueError(answer["error"])
    return answer


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--listen", type=host_port, required=True)
    ap.add_argument("--upstream", type=host_port, required=True)
    ap.add_argument("--control", type=Path, required=True)
    args = ap.parse_args(argv)
    try:
        asyncio.run(serve(args.listen, args.upstream, args.control))
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
