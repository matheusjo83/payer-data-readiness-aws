# k6 for the C3 load task (A-53, D-65): upstream v3.7.0's k6 image (make fhir-perf, item 9.3),
# pinned by digest in upstream.lock, with only zlib upgraded to the release Alpine fixed
# CVE-2026-4738 in. The k6 binary, the user, the working directory and the entrypoint are the base
# image's; the k6 workflow checks the binary and the package list against the base on each build.
# Not built into the v0.6.0 images and not run before C3 is authorized.
#
#   docker build -t pdr-k6:local images/k6
FROM grafana/k6:2.4.0@sha256:d41bb79cd8de5a7ad619b53570e3712633e8bff0937010a5c6c57a4747e7a276
USER root
RUN apk upgrade --no-cache zlib && apk info -e "zlib=1.4-r0"
USER 12345
