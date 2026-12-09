#!/usr/bin/env bash
# Download the latest static GPL ffmpeg and ffprobe build into a folder.
# Usage: bash packaging/fetch_ffmpeg.sh <x86_64|aarch64> <dest_dir>
set -euo pipefail
export LC_ALL=C

[ "$#" -eq 2 ] || { printf 'Usage: bash packaging/fetch_ffmpeg.sh <x86_64|aarch64> <dest_dir>\n' >&2; exit 1; }
case "$1" in
    x86_64) ff_arch="linux64" ;;
    aarch64) ff_arch="linuxarm64" ;;
    *) printf 'Unknown architecture: %s\n' "$1" >&2; exit 1 ;;
esac
dest="$2"

missing=""
for cmd in curl tar xz find head; do
    command -v "$cmd" >/dev/null 2>&1 || missing="$missing $cmd"
done
[ -z "$missing" ] || { printf 'Missing commands:%s\n' "$missing" >&2; exit 1; }

work="$(mktemp -d "${TMPDIR:-/tmp}/ffmpeg.XXXXXX")"
trap 'rm -rf -- "$work"' EXIT

curl -fsSL -o "$work/ffmpeg.tar.xz" \
    "https://github.com/BtbN/FFmpeg-Builds/releases/download/latest/ffmpeg-master-latest-${ff_arch}-gpl.tar.xz"
mkdir -p -- "$work/x" "$dest"
xz -dc "$work/ffmpeg.tar.xz" | tar -xf - -C "$work/x"
ffbin="$(find "$work/x" -type f -name ffmpeg | head -n 1)"
[ -n "$ffbin" ] || { printf 'ffmpeg not found in the archive\n' >&2; exit 1; }
cp -- "$ffbin" "$dest/ffmpeg"
cp -- "$(dirname "$ffbin")/ffprobe" "$dest/ffprobe"
chmod +x "$dest/ffmpeg" "$dest/ffprobe"
printf 'ffmpeg -> %s\n' "$dest"
