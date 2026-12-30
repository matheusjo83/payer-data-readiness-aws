#!/usr/bin/env bash
# Install the pinned lint and security scanners into the git-ignored .tools/ directory
# (D-36, D-37). Nothing is installed system-wide and no account is used.
#
#   tools/security/install.sh            # then: export PATH="$PWD/.tools/bin:$PATH"
#
# Linux x86_64 and aarch64. Archives are verified against SHA-256 values pinned below, taken on
# 2026-12-08 from the official checksum file of each release (actionlint, OSV-Scanner, Grype).
# ShellCheck publishes no checksum file: its value was computed on the first download, so it
# detects a later change of the artifact, not a compromised original. ShellCheck v0.11.0 is
# pinned instead of v0.12.0, released five days before (a week's delay before adopting a new
# release of a security tool). Ruff and zizmor come from PyPI with pip --require-hashes
# (requirements-lint.txt). A mismatch aborts the installation.
set -euo pipefail

SHELLCHECK_VERSION=0.11.0
ACTIONLINT_VERSION=1.7.12
OSV_SCANNER_VERSION=2.7.1
GRYPE_VERSION=0.122.1

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
TOOLS="$ROOT/.tools"
BIN="$TOOLS/bin"
cd "$ROOT"  # the caller may stand in the checkout of a pull request, and `python3 -m` imports from the current folder

case "$(uname -s)_$(uname -m)" in
  Linux_x86_64) GOARCH=amd64 ARCH=x86_64 ;;
  Linux_aarch64 | Linux_arm64) GOARCH=arm64 ARCH=aarch64 ;;
  *) echo "unsupported platform: $(uname -s) $(uname -m)" >&2; exit 1 ;;
esac

pinned() {  # pinned TOOL ARCH -> SHA-256
  case "$1_$2" in
    shellcheck_x86_64) echo 8c3be12b05d5c177a04c29e3c78ce89ac86f1595681cab149b65b97c4e227198 ;;
    shellcheck_aarch64) echo 12b331c1d2db6b9eb13cfca64306b1b157a86eb69db83023e261eaa7e7c14588 ;;
    actionlint_x86_64) echo 8aca8db96f1b94770f1b0d72b6dddcb1ebb8123cb3712530b08cc387b349a3d8 ;;
    actionlint_aarch64) echo 325e971b6ba9bfa504672e29be93c24981eeb1c07576d730e9f7c8805afff0c6 ;;
    osv-scanner_x86_64) echo fb7dab19a8bd9bbe5c3189f09d4b7ee1820c9553a23bac202648a56efd2f6ee8 ;;
    osv-scanner_aarch64) echo 983d22fbad9724514e3fcc6acc83b5fa64c5ffa6b0d9f510028f22c1b223ff81 ;;
    grype_x86_64) echo f1ba7e2917ee1395618de20a98da0aa7c0fb1788927797651047c50502a37538 ;;
    grype_aarch64) echo 819e5be3d9516432fedb7b6b56df7306c3a16607606dfc05826eefbb00e471da ;;
  esac
}

# fetch URL EXPECTED_SHA256 FILE: download into DIR (fresh temp directory) and verify.
fetch() {
  local url=$1 expected=$2 out=$3 actual
  curl -fsSL --proto '=https' --tlsv1.2 "$url" -o "$out"
  actual="$(sha256sum "$out" | cut -d' ' -f1)"
  if [[ "$actual" != "$expected" ]]; then
    echo "checksum mismatch for $url: expected $expected, got $actual" >&2
    exit 1
  fi
}

mkdir -p "$BIN"
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT
gh_dl=https://github.com

if [[ "$("$BIN/shellcheck" --version 2>/dev/null | sed -n 2p)" != "version: $SHELLCHECK_VERSION" ]]; then
  fetch "$gh_dl/koalaman/shellcheck/releases/download/v$SHELLCHECK_VERSION/shellcheck-v$SHELLCHECK_VERSION.linux.$ARCH.tar.xz" \
    "$(pinned shellcheck "$ARCH")" "$tmp/sc.tar.xz"
  tar -xJf "$tmp/sc.tar.xz" -C "$tmp" "shellcheck-v$SHELLCHECK_VERSION/shellcheck"
  install -m 0755 "$tmp/shellcheck-v$SHELLCHECK_VERSION/shellcheck" "$BIN/shellcheck"
fi

if [[ "$("$BIN/actionlint" -version 2>/dev/null | sed -n 1p)" != "$ACTIONLINT_VERSION" ]]; then
  fetch "$gh_dl/rhysd/actionlint/releases/download/v$ACTIONLINT_VERSION/actionlint_${ACTIONLINT_VERSION}_linux_$GOARCH.tar.gz" \
    "$(pinned actionlint "$ARCH")" "$tmp/al.tar.gz"
  tar -xzf "$tmp/al.tar.gz" -C "$tmp" actionlint
  install -m 0755 "$tmp/actionlint" "$BIN/actionlint"
fi

if ! "$BIN/osv-scanner" --version 2>/dev/null | grep -q "osv-scanner version: $OSV_SCANNER_VERSION"; then
  fetch "$gh_dl/google/osv-scanner/releases/download/v$OSV_SCANNER_VERSION/osv-scanner_linux_$GOARCH" \
    "$(pinned osv-scanner "$ARCH")" "$tmp/osv-scanner"
  install -m 0755 "$tmp/osv-scanner" "$BIN/osv-scanner"
fi

if ! "$BIN/grype" version 2>/dev/null | grep -qE "^Version: +$GRYPE_VERSION$"; then
  fetch "$gh_dl/anchore/grype/releases/download/v$GRYPE_VERSION/grype_${GRYPE_VERSION}_linux_$GOARCH.tar.gz" \
    "$(pinned grype "$ARCH")" "$tmp/grype.tar.gz"
  tar -xzf "$tmp/grype.tar.gz" -C "$tmp" grype
  install -m 0755 "$tmp/grype" "$BIN/grype"
fi

if ! cmp -s "$ROOT/tools/security/requirements-lint.txt" "$TOOLS/venv-lint/.installed" 2>/dev/null; then
  python3 -I -m venv "$TOOLS/venv-lint"
  "$TOOLS/venv-lint/bin/pip" install --quiet --disable-pip-version-check --require-hashes --only-binary=:all: \
    -r "$ROOT/tools/security/requirements-lint.txt"
  ln -sf "$TOOLS/venv-lint/bin/ruff" "$TOOLS/venv-lint/bin/zizmor" "$BIN/"
  cp "$ROOT/tools/security/requirements-lint.txt" "$TOOLS/venv-lint/.installed"
fi
