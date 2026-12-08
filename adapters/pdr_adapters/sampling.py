"""Resource sampling from cgroup v2 (0.3-08), in place of `docker stats`.

Inside a container (a Fargate task), /sys/fs/cgroup is the container's own cgroup: memory.current
and cpu.stat cover every process of the step. Upstream's DockerSampler records, per container and
step, the peak memory (MB) and the mean CPU percentage where 100 is one CPU (docker's CPUPerc);
this sampler records the same two numbers under the same names for the task. On a host without a
container cgroup (no memory.current at the root), it records nothing and says why.
"""

from __future__ import annotations

import threading
import time
from pathlib import Path

CGROUP = Path("/sys/fs/cgroup")


def available(root: Path = CGROUP) -> bool:
    return (root / "memory.current").is_file() and (root / "cpu.stat").is_file()


def cpu_usage_usec(root: Path) -> int:
    for line in (root / "cpu.stat").read_text().splitlines():
        key, _, value = line.partition(" ")
        if key == "usage_usec":
            return int(value)
    raise ValueError("cpu.stat has no usage_usec")


class CgroupSampler:
    def __init__(self, interval: float = 1.0, root: Path = CGROUP):
        self.interval, self.root = interval, root
        self.samples: list[tuple[float, float]] = []   # (memory MB, CPU % of one CPU)
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)

    def _run(self):
        last_cpu, last_t = cpu_usage_usec(self.root), time.monotonic()
        while not self._stop.wait(self.interval):
            try:
                mem = int((self.root / "memory.current").read_text()) / 2 ** 20
                cpu, t = cpu_usage_usec(self.root), time.monotonic()
            except (OSError, ValueError):
                continue
            pct = (cpu - last_cpu) / ((t - last_t) * 1e6) * 100 if t > last_t else 0.0
            self.samples.append((mem, pct))
            last_cpu, last_t = cpu, t

    def start(self) -> "CgroupSampler":
        self._thread.start()
        return self

    def stop(self) -> dict:
        self._stop.set()
        self._thread.join(timeout=10)
        if not self.samples:
            return {"samples": 0}
        return {"peak_mem_mb": round(max(m for m, _ in self.samples), 1),
                "mean_cpu_pct": round(sum(c for _, c in self.samples) / len(self.samples), 1),
                "samples": len(self.samples)}
