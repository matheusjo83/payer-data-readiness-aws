"""A proxy in front of PostgreSQL that loses one COMMIT: before it reaches the server, or its answer after it.

It reads the client's side of the protocol only as far as needed: simple queries, message by message. Loopback and
tests only; it needs a client that connects with sslmode=disable. Standard library only.
"""

from __future__ import annotations

import socket
import struct
import threading


class CommitProxy:
    """`arm("before"|"after", nth=1)`: of the transactions that register new data files from now on, the nth loses its
    COMMIT, once, and its connection with it."""

    def __init__(self, host: str, port: int):
        self.upstream = (host, port)
        self.mode, self.countdown, self.lost = None, 0, 0
        self.guard = threading.Lock()
        self.pairs: list[tuple[socket.socket, socket.socket]] = []
        self.server = socket.create_server(("127.0.0.1", 0))
        self.port = self.server.getsockname()[1]
        threading.Thread(target=self._accept, daemon=True).start()

    def arm(self, mode: str, nth: int = 1) -> None:
        with self.guard:
            self.mode, self.countdown = mode, nth

    def cut(self) -> None:
        """Every connection of now, at once."""
        for a, b in self.pairs:
            self._drop(a, b)
        self.pairs.clear()

    def close(self) -> None:
        self.server.close()
        self.cut()

    @staticmethod
    def _drop(*socks: socket.socket) -> None:
        for s in socks:
            try:
                s.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            s.close()

    def _accept(self) -> None:
        while True:
            try:
                client, _ = self.server.accept()
            except OSError:
                return
            up = socket.create_connection(self.upstream)
            self.pairs.append((client, up))
            swallow = threading.Event()  # the server's answer is not passed on any more
            threading.Thread(target=self._to_server, args=(client, up, swallow), daemon=True).start()
            threading.Thread(target=self._to_client, args=(client, up, swallow), daemon=True).start()

    def _is_the_one(self, kind: bytes, body: bytes, seen: dict) -> str | None:
        if kind != b"Q":
            return None
        if body.rstrip(b"\0; \n").upper() != b"COMMIT":
            seen["files"] = (seen.get("files", False) and not body.upper().startswith(b"BEGIN")) or (
                b"INSERT INTO" in body and b"ducklake_data_file" in body)
            return None
        if not seen.pop("files", False):
            return None
        with self.guard:
            if self.mode is None:
                return None
            self.countdown -= 1
            if self.countdown:
                return None
            mode, self.mode = self.mode, None
            self.lost += 1
            return mode

    def _to_server(self, client, up, swallow) -> None:
        f, seen = client.makefile("rb"), {}
        try:
            head = f.read(4)
            up.sendall(head + f.read(struct.unpack("!I", head)[0] - 4))  # the startup message has no type
            while kind := f.read(1):
                size = f.read(4)
                body = f.read(struct.unpack("!I", size)[0] - 4)
                mode = self._is_the_one(kind, body, seen)
                if mode == "before":
                    break
                if mode == "after":
                    swallow.set()
                up.sendall(kind + size + body)
                if mode == "after":
                    return  # _to_client waits for the server's answer, then drops both
        except (OSError, struct.error, ValueError):
            pass
        self._drop(client, up)

    def _to_client(self, client, up, swallow) -> None:
        try:
            while data := up.recv(65536):
                if swallow.is_set() and b"COMMIT\0" in data:
                    break
                client.sendall(data)
        except OSError:
            pass
        self._drop(client, up)
