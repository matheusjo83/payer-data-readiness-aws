#!/bin/sh
# 0.8-81: remove every package built from Debian's `perl` source, and Perl modules packaged
# for it, from an image's final filesystem. Run as root in the stage that the image's last stage
# copies whole (`FROM scratch` + `COPY --from=... / /`), so no layer of the published image keeps a
# removed file: the packages are gone, not hidden from a scanner.
#
# Debian marks perl-base Essential; nothing in these images runs Perl after the build (checked by
# images/smoke.sh). The PostgreSQL clients installed through postgresql-common are reached through
# pg_wrapper, a Perl script: each such command is linked to its real binary in /usr/local/bin,
# which comes before /usr/bin on every image's PATH.
set -eu
for w in /usr/bin/*; do
  [ "$(readlink "$w" 2>/dev/null)" = "../share/postgresql-common/pg_wrapper" ] || continue
  n="$(basename "$w")"
  real="$(find /usr/lib/postgresql -path "*/bin/$n" 2>/dev/null | sort -V | tail -n 1)"
  if [ -n "$real" ]; then ln -s "$real" "/usr/local/bin/$n"; fi
done
pkgs="$(dpkg-query -W -f='${binary:Package} ${source:Package}\n' | awk '$2 == "perl" || $1 ~ /-perl(:|$)/ {print $1}')"
if [ -n "$pkgs" ]; then
  echo "noperl: purging $(echo "$pkgs" | tr '\n' ' ')"
  # shellcheck disable=SC2086
  dpkg --purge --force-remove-essential --force-depends $pkgs
fi
if dpkg-query -W -f='${source:Package}\n' | grep -qx perl; then echo "noperl: a perl package is left" >&2; exit 1; fi
if command -v perl > /dev/null; then echo "noperl: a perl binary is left" >&2; exit 1; fi
# Logs and the ldconfig cache the purge rewrites differ per build (reproducible builds, A-81).
rm -f /var/log/dpkg.log /var/log/alternatives.log /var/cache/ldconfig/aux-cache
