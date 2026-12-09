#!/usr/bin/env bash
# Print the newest Python version (like 3.14) that actions/setup-python can install on this runner
# and that every package in the requirements has a wheel for, on this CPU and glibc.
# Usage: bash packaging/pick_python.sh <standard|ai> [arch glibc os_version]
# The optional arguments stand in for this machine's (aarch64 2.39 24.04), for trying it elsewhere.
# Packages in packaging/source_builds.txt may build from source here, but the version picked must
# also have a wheel of every package on x86_64. That keeps a source build on a Python its upstream
# supports (a Rust extension, for one, will not build on a Python newer than its bindings know).
# Why: "3.x" picks a Python the day it is released, before every package ships wheels for it, and
# pip then tries to compile Qt or Rust code on the runner. A fixed version goes stale instead.
set -euo pipefail
export LC_ALL=C

usage() {
    printf 'Usage: bash packaging/pick_python.sh <standard|ai> [arch glibc os_version]\n' >&2
    exit 1
}

{ [ "$#" -eq 1 ] || [ "$#" -eq 4 ]; } || usage
flavor="$1"
case "$flavor" in
    standard|ai) ;;
    *) usage ;;
esac

missing=""
for cmd in python3 curl getconf uname; do
    command -v "$cmd" >/dev/null 2>&1 || missing="$missing $cmd"
done
[ -z "$missing" ] || { printf 'Missing commands:%s\n' "$missing" >&2; exit 1; }

if [ "$#" -eq 4 ]; then
    arch="$2"
    glibc="$3"
    os_version="$4"
else
    arch="$(uname -m)"
    glibc="$(getconf GNU_LIBC_VERSION)"
    glibc="${glibc#glibc }"
    # shellcheck disable=SC1091
    os_version="$(. /etc/os-release && printf '%s' "$VERSION_ID")"
fi
case "$arch" in
    x86_64) manifest_arch="x64" ;;
    aarch64) manifest_arch="arm64" ;;
    *) printf 'Unknown architecture: %s\n' "$arch" >&2; exit 1 ;;
esac
platform="${arch}-manylinux_${glibc//./_}"

root="$(cd "$(dirname "$0")/.." && pwd)"
reqs=("$root/requirements.txt")
if [ "$flavor" = "ai" ]; then
    reqs+=("$root/requirements-ai.txt")
fi

source_ok=()
while read -r name flavors _; do
    case "$name" in ''|'#'*) continue ;; esac
    case ",$flavors," in
        *",$flavor,"*) source_ok+=(--no-binary "$name") ;;
    esac
done < "$root/packaging/source_builds.txt"

work="$(mktemp -d "${TMPDIR:-/tmp}/pick_python.XXXXXX")"
trap 'rm -rf -- "$work"' EXIT

# uv resolves for another Python and platform without installing anything
python3 -m venv "$work/venv"
"$work/venv/bin/python" -m pip install -q uv
uv="$work/venv/bin/uv"

curl -fsSL -o "$work/manifest.json" \
    "https://raw.githubusercontent.com/actions/python-versions/main/versions-manifest.json"
candidates="$(python3 - "$work/manifest.json" "$manifest_arch" "$os_version" <<'PY'
import json, sys
data = json.load(open(sys.argv[1]))
arch, osv = sys.argv[2], sys.argv[3]
seen = []
for rel in data:
    if not rel.get("stable"):
        continue
    if not any(f["platform"] == "linux" and f["arch"] == arch and f.get("platform_version") == osv
               for f in rel["files"]):
        continue
    minor = ".".join(rel["version"].split(".")[:2])
    if minor not in seen:
        seen.append(minor)
print("\n".join(sorted(seen, key=lambda v: tuple(map(int, v.split("."))), reverse=True)[:6]))
PY
)"
[ -n "$candidates" ] || { printf 'setup-python offers no Python for %s on Ubuntu %s\n' "$arch" "$os_version" >&2; exit 1; }

resolves() {
    # resolves <version> <platform> [extra uv args...]
    local v="$1" p="$2"
    shift 2
    "$uv" pip compile -q "${reqs[@]}" --python-version "$v" --python-platform "$p" \
        --only-binary :all: --index-strategy unsafe-best-match "$@" -o /dev/null >"$work/err" 2>&1
}

report() {
    # a network failure says nothing about wheels: stop rather than settle for an older Python
    if grep -qE 'Failed to fetch|Request failed|error sending request' "$work/err"; then
        cat -- "$work/err" >&2
        printf 'Could not reach a package index, so no Python was picked\n' >&2
        exit 1
    fi
    printf 'Python %s: not every package has a %s wheel yet:\n' "$1" "$2" >&2
    grep -v '^warning:' "$work/err" | grep -iE 'because|no usable|error' | head -n 6 >&2 || true
}

while IFS= read -r version; do
    if ! resolves "$version" "$platform" "${source_ok[@]}"; then
        report "$version" "$platform"
        continue
    fi
    if ! resolves "$version" x86_64-manylinux_2_39; then
        report "$version" x86_64-manylinux_2_39
        continue
    fi
    printf '%s\n' "$version"
    exit 0
done <<< "$candidates"

printf 'No Python version has wheels for everything on %s\n' "$platform" >&2
exit 1
