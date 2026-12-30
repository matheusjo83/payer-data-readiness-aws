# Pipeline image (0.3-01, D-31): every batch step of the pinned upstream through `pdr-step`.
#
#   tools/upstream/fetch.sh && tools/upstream/prepare.sh
#   docker buildx build -f images/pipeline/Dockerfile --build-context upstream=.build/upstream .
#
# Upstream enters only through the `upstream` named context: the prepared copy of the pinned
# commit with the listed patches (D-26, D-33). Base images are pinned by digest (multi-arch
# indexes: amd64 and arm64). Inputs (Synthea, the validator, code systems, FHIR packages) are not
# baked in: `pdr-step` places them from the staged input location (PDR_INPUTS) before a step.

FROM eclipse-temurin:17-jre@sha256:d5ba8a33c5ed157816c148ec3010926438430d197cd435324c9ef17fd86df75f AS jre

FROM python:3.12-slim@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016 AS full

# Reproducible build (A-81, O-2): images/build.sh passes the commit time. It sets the image's
# `created` time; pip compiles hash-based .pyc files; BuildKit clamps file times to it
# (rewrite-timestamp). No pip cache (the nested sdist build ignores --no-cache-dir) and no
# build-time logs are kept.
ARG SOURCE_DATE_EPOCH
ENV PIP_NO_CACHE_DIR=1

# make (steps are upstream's make targets), the psql client (the docker shim and the reset),
# CA certificates (S3, registries, tx.fhir.org); Java 17 from Temurin for Synthea and the validator.
RUN apt-get update \
    && apt-get install -y --no-install-recommends make postgresql-client ca-certificates \
    && rm -rf /var/lib/apt/lists/* /var/log/apt /var/log/dpkg.log /var/log/alternatives.log \
        /var/cache/ldconfig/aux-cache
COPY --from=jre /opt/java/openjdk /opt/java/openjdk
ENV JAVA_HOME=/opt/java/openjdk \
    PATH=/opt/adapters/bin:/opt/java/openjdk/bin:$PATH \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PYTHONDONTWRITEBYTECODE=1

# Upstream's pinned requirements, then the adapters' only addition (boto3, pinned). Their indirect
# dependencies come from constraints.txt (0.8-106): without it pip takes the newest ones allowed. A
# package that is missing, extra or at another version fails the build. --no-deps: nothing outside that
# list is even downloaded. One dependency that dbt-core declares is left out on purpose (D-125):
# dbt-core-experimental-parser, a native program of 174 MB with its own Rust libraries, used only with
# --use-v2-parser. `pip check` must report exactly that and nothing else.
COPY --from=upstream requirements.txt /tmp/upstream-requirements.txt
COPY images/pipeline/requirements.txt /tmp/adapter-requirements.txt
COPY images/pipeline/constraints.txt /tmp/constraints.txt
RUN pip install --no-cache-dir --no-deps -r /tmp/upstream-requirements.txt -r /tmp/adapter-requirements.txt -r /tmp/constraints.txt \
    && { pip check > /tmp/check.txt || true; } \
    && echo "dbt-core 1.12.5 requires dbt-core-experimental-parser, which is not installed." | diff - /tmp/check.txt \
    && rm /tmp/check.txt \
    && pip list --format=freeze --exclude pip > /tmp/installed.txt \
    && grep -v '^#' /tmp/constraints.txt | diff - /tmp/installed.txt \
    && rm /tmp/installed.txt

RUN useradd --uid 10001 --create-home --shell /usr/sbin/nologin pdr
# 0.8-76, 0.8-83: the task's root filesystem is read-only; /scratch is its only writable volume, and
# Fargate gives an empty volume to root (mode 0755) unless the image declares the path (VOLUME below).
RUN mkdir -p /scratch && chown 10001:10001 /scratch && chmod 0700 /scratch
COPY --from=upstream --chown=10001:10001 . /opt/upstream
COPY --chown=0:0 adapters /opt/adapters
# The SMART client keys' families and secrets (A-58, D-68), read by pdr_adapters.smart_keys.
COPY --chown=0:0 infra/smart-keys.json /opt/adapters/smart-keys.json
USER 10001
# Where the key families' init container writes the keys (task volumes mounted there; owned by
# the pipeline user so the volumes start with that owner).
RUN mkdir -p /opt/upstream/data/fhir_auth/keys /opt/upstream/data/fhir_auth/gateway \
    && chmod 0700 /opt/upstream/data/fhir_auth/keys /opt/upstream/data/fhir_auth/gateway
# DuckDB extensions in the user's extension directory, so a step needs no extension download.
RUN python -c "import duckdb; c = duckdb.connect(); [c.execute(f'INSTALL {e}') for e in ('ducklake', 'postgres', 'httpfs', 'aws')]"

# Declared last: the volumes start with these directories' owners and modes (ECS bind mounts).
VOLUME ["/scratch", "/opt/upstream/data/fhir_auth/keys", "/opt/upstream/data/fhir_auth/gateway"]

WORKDIR /opt/upstream
# Upstream writes into its own tree (data/, tools/, dbt/target, dbt/logs): every step runs in a
# working copy under /scratch (pdr-step, PDR_WORK_DIR), and its result goes there too.
ENV PDR_UPSTREAM_DIR=/opt/upstream \
    PDR_PLATFORM=aws \
    PDR_LOG_FORMAT=json \
    PDR_WORK_DIR=/scratch/upstream \
    PDR_RESULTS_DIR=/scratch/results
ENTRYPOINT ["pdr-step"]
CMD ["--help"]

# 0.8-81: the image itself is the stage above without any package of Debian's perl source
# (images/noperl.sh), as one layer, so no layer keeps a removed file. Its configuration is the
# stage's, declared again; images/build.sh checks they are the same (noperl_derive.py same-config).
FROM full AS noperl
USER root
COPY --chmod=0755 images/noperl.sh /tmp/noperl.sh
RUN /tmp/noperl.sh && rm /tmp/noperl.sh

FROM scratch
COPY --from=noperl / /
ENV PATH=/opt/adapters/bin:/opt/java/openjdk/bin:/usr/local/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin \
    LANG=C.UTF-8 \
    GPG_KEY=7169605F62C751356D054A26A821E680E5FA6305 \
    PYTHON_VERSION=3.12.16 \
    PYTHON_SHA256=b5796915dc45ff745cfb4e990a7e7c93d6f546328a102ce31448d69ebc37575c \
    PIP_NO_CACHE_DIR=1 \
    JAVA_HOME=/opt/java/openjdk \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PDR_UPSTREAM_DIR=/opt/upstream \
    PDR_PLATFORM=aws \
    PDR_LOG_FORMAT=json \
    PDR_WORK_DIR=/scratch/upstream \
    PDR_RESULTS_DIR=/scratch/results
USER 10001
VOLUME ["/scratch", "/opt/upstream/data/fhir_auth/keys", "/opt/upstream/data/fhir_auth/gateway"]
WORKDIR /opt/upstream
ENTRYPOINT ["pdr-step"]
CMD ["--help"]
