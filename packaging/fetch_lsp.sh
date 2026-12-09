#!/usr/bin/env bash
# Download the latest LSP Plugins release and copy its VST3 bundle into a folder.
# Usage: bash packaging/fetch_lsp.sh <x86_64|aarch64> <dest_dir>
# Leaves <dest_dir>/lsp-plugins.vst3. Uses GITHUB_TOKEN when set, for the API rate limit.
set -euo pipefail
export LC_ALL=C

[ "$#" -eq 2 ] || { printf 'Usage: bash packaging/fetch_lsp.sh <x86_64|aarch64> <dest_dir>\n' >&2; exit 1; }
case "$1" in
    x86_64|aarch64) arch="$1" ;;
    *) printf 'Unknown architecture: %s\n' "$1" >&2; exit 1 ;;
esac
dest="$2"

missing=""
for cmd in curl python3 7z find head; do
    command -v "$cmd" >/dev/null 2>&1 || missing="$missing $cmd"
done
[ -z "$missing" ] || { printf 'Missing commands:%s\n' "$missing" >&2; exit 1; }

work="$(mktemp -d "${TMPDIR:-/tmp}/lsp.XXXXXX")"
trap 'rm -rf -- "$work"' EXIT

api="https://api.github.com/repos/lsp-plugins/lsp-plugins/releases/latest"
if [ -n "${GITHUB_TOKEN:-}" ]; then
    curl -fsSL -H "Authorization: Bearer $GITHUB_TOKEN" -o "$work/release.json" "$api"
else
    curl -fsSL -o "$work/release.json" "$api"
fi
url="$(python3 - "$work/release.json" "$arch" <<'PY'
import json, sys
data = json.load(open(sys.argv[1]))
want = f"-Linux-{sys.argv[2]}.7z"
urls = [a["browser_download_url"] for a in data["assets"] if a["name"].endswith(want)]
print(urls[0] if urls else "")
PY
)"
[ -n "$url" ] || { printf 'No LSP Plugins Linux %s archive in the latest release.\n' "$arch" >&2; exit 1; }
printf 'LSP Plugins: %s\n' "$url"
curl -fsSL -o "$work/lsp.7z" "$url"
7z x -y -o"$work/x" "$work/lsp.7z" >/dev/null
vst3="$(find "$work/x" -type d -name 'lsp-plugins.vst3' | head -n 1)"
[ -n "$vst3" ] || { printf 'lsp-plugins.vst3 not found in the archive\n' >&2; exit 1; }
mkdir -p -- "$dest"
rm -rf -- "${dest:?}/lsp-plugins.vst3"
cp -R -- "$vst3" "$dest/"
printf 'LSP VST3 -> %s/lsp-plugins.vst3\n' "$dest"
