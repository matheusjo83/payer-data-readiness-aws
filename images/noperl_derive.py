#!/usr/bin/env python3
"""0.8-81: Dockerfile of the perl-free image derived from a built image, or the check that
two images have the same configuration.

  noperl_derive.py dockerfile IMAGE   the derived image: images/noperl.sh as root in a stage, then
                                      one layer from that filesystem (FROM scratch) and IMAGE's
                                      configuration declared again, field by field
  noperl_derive.py same-config A B    exit 1 when the configurations differ (env, user, working
                                      directory, entrypoint, command, ports, volumes, health check,
                                      stop signal, labels)

For the images built from upstream's Dockerfiles (dashboard, legacy-db), which this repository
does not change; the pipeline and API Dockerfiles have the same stages written out.
"""
import json
import subprocess
import sys

FIELDS = ("Env", "User", "WorkingDir", "Entrypoint", "Cmd", "ExposedPorts", "Volumes", "Healthcheck",
          "StopSignal", "Labels")


def config(image: str) -> dict:
    out = subprocess.run(["docker", "image", "inspect", "--format", "{{json .Config}}", image],
                         check=True, capture_output=True, text=True).stdout
    c = json.loads(out)
    c = {k: c.get(k) or None for k in FIELDS}
    c["WorkingDir"] = c["WorkingDir"] or "/"  # unset means /; an image from scratch reports /
    return c


def duration(ns: int) -> str:
    return f"{ns // 1_000_000}ms"


def dockerfile(image: str) -> str:
    c = config(image)
    lines = [f"FROM {image} AS full", "USER root", "COPY --chmod=0755 noperl.sh /tmp/noperl.sh",
             "RUN /tmp/noperl.sh && rm /tmp/noperl.sh", "", "FROM scratch", "COPY --from=full / /"]
    for e in c["Env"] or []:
        k, v = e.split("=", 1)
        lines.append(f"ENV {k}={json.dumps(v)}")
    if c["Labels"]:
        lines += [f"LABEL {json.dumps(k)}={json.dumps(v)}" for k, v in sorted(c["Labels"].items())]
    if c["ExposedPorts"]:
        lines.append("EXPOSE " + " ".join(sorted(c["ExposedPorts"])))
    if c["Volumes"]:
        lines.append("VOLUME " + json.dumps(sorted(c["Volumes"])))
    if c["WorkingDir"]:
        lines.append(f"WORKDIR {c['WorkingDir']}")
    if c["StopSignal"]:
        lines.append(f"STOPSIGNAL {c['StopSignal']}")
    h = c["Healthcheck"]
    if h:
        test = h["Test"]
        opts = [f"--{o}={duration(h[k])}" for o, k in (("interval", "Interval"), ("timeout", "Timeout"),
                                                         ("start-period", "StartPeriod")) if h.get(k)]
        opts += [f"--retries={h['Retries']}"] if h.get("Retries") else []
        if test[0] == "CMD-SHELL":
            lines.append(f"HEALTHCHECK {' '.join(opts)} CMD {test[1]}")
        elif test[0] == "CMD":
            lines.append(f"HEALTHCHECK {' '.join(opts)} CMD {json.dumps(test[1:])}")
        else:
            lines.append("HEALTHCHECK NONE")
    if c["User"]:
        lines.append(f"USER {c['User']}")
    if c["Entrypoint"]:
        lines.append(f"ENTRYPOINT {json.dumps(c['Entrypoint'])}")
    lines.append(f"CMD {json.dumps(c['Cmd'] or [])}" if c["Cmd"] or c["Entrypoint"] else "")
    return "\n".join(lines).rstrip() + "\n"


def main(argv: list[str]) -> int:
    if len(argv) == 2 and argv[0] == "dockerfile":
        sys.stdout.write(dockerfile(argv[1]))
        return 0
    if len(argv) == 3 and argv[0] == "same-config":
        a, b = config(argv[1]), config(argv[2])
        diff = [k for k in FIELDS if a[k] != b[k]]
        for k in diff:
            print(f"configuration differs in {k}: {argv[1]} {a[k]!r}, {argv[2]} {b[k]!r}", file=sys.stderr)
        return 1 if diff else 0
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
