# API image (0.3-01, D-31): the SMART authorization server and the FHIR gateways.
#
#   docker buildx build -f images/api/Dockerfile --build-context upstream=.build/upstream .
#
# Upstream's fhir/gateway/Dockerfile installs the same three packages and mounts the code at run
# time; a Fargate task has no bind mounts, so the code is copied in. The pins below must equal
# upstream's (checked by tests/test_images.py). The HAPI servers use upstream's image, mirrored by
# digest (upstream.lock), not rebuilt.

FROM python:3.12-slim@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016 AS full
# Reproducible build (A-81, O-2): see images/pipeline/Dockerfile.
ARG SOURCE_DATE_EPOCH
ENV PIP_NO_CACHE_DIR=1
RUN pip install --no-cache-dir --disable-pip-version-check pyjwt==2.15.1 cryptography==50.0.2 "psycopg[binary]==3.3.6"
RUN useradd --uid 10001 --create-home --shell /usr/sbin/nologin pdr
COPY --from=upstream fhir/gateway /opt/gateway
COPY --from=upstream fhir/auth /opt/auth
# The outage proxy of the test profile (A-52, D-66): run only when the task definition is rendered
# with test_profile (modules/ecs); standard library only.
COPY adapters/pdr_adapters/outage_proxy.py /opt/pdr/outage_proxy.py
# The init container of the API task (A-58, D-68): receives the gateway keys from ECS and writes
# them read-only on task volumes mounted at /run/pdr/fhir_auth/{keys,gateway}; the directories
# exist in the image, owned by the API user, so the volumes start with that owner.
COPY adapters/pdr_adapters/key_init.py /opt/pdr/key_init.py
RUN mkdir -p /run/pdr/fhir_auth/keys /run/pdr/fhir_auth/gateway \
    && chown -R 10001:10001 /run/pdr && chmod 0700 /run/pdr/fhir_auth/keys /run/pdr/fhir_auth/gateway
# Fargate gives an empty volume to root unless the image declares the path (0.8-83).
VOLUME ["/run/pdr/fhir_auth/keys", "/run/pdr/fhir_auth/gateway"]
USER 10001
ENV PYTHONUNBUFFERED=1
EXPOSE 8080
# The task definition chooses the program, as upstream's Compose file does:
#   python -I /opt/auth/server.py --port 8080      (authorization server)
#   python -I /opt/gateway/gateway.py --port 8080  (gateways)
CMD ["python", "-I", "/opt/gateway/gateway.py", "--port", "8080"]

# 0.8-81: the image itself is the stage above without any package of Debian's perl source
# (images/noperl.sh), as one layer; its configuration declared again (checked by images/build.sh).
FROM full AS noperl
USER root
COPY --chmod=0755 images/noperl.sh /tmp/noperl.sh
RUN /tmp/noperl.sh && rm /tmp/noperl.sh

FROM scratch
COPY --from=noperl / /
ENV PATH=/usr/local/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin \
    LANG=C.UTF-8 \
    GPG_KEY=7169605F62C751356D054A26A821E680E5FA6305 \
    PYTHON_VERSION=3.12.16 \
    PYTHON_SHA256=b5796915dc45ff745cfb4e990a7e7c93d6f546328a102ce31448d69ebc37575c \
    PIP_NO_CACHE_DIR=1 \
    PYTHONUNBUFFERED=1
VOLUME ["/run/pdr/fhir_auth/keys", "/run/pdr/fhir_auth/gateway"]
USER 10001
EXPOSE 8080
CMD ["python", "-I", "/opt/gateway/gateway.py", "--port", "8080"]
