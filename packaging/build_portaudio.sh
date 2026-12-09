#!/usr/bin/env bash
# Build PortAudio from its current source with ALSA only and copy libportaudio.so.2 into a folder.
# Usage: bash packaging/build_portaudio.sh <dest_dir>
# Why build it: distro packages link libjack, which many desktops do not have installed. ALSA alone
# reaches PipeWire and PulseAudio through their ALSA plugins, so nothing is lost.
# Needs a C compiler, cmake and the ALSA headers (libasound2-dev, alsa-lib-devel, or whichever).
set -euo pipefail
export LC_ALL=C

[ "$#" -eq 1 ] || { printf 'Usage: bash packaging/build_portaudio.sh <dest_dir>\n' >&2; exit 1; }
dest="$1"

missing=""
for cmd in git cmake cc find head; do
    command -v "$cmd" >/dev/null 2>&1 || missing="$missing $cmd"
done
[ -z "$missing" ] || { printf 'Missing commands:%s\n' "$missing" >&2; exit 1; }

work="$(mktemp -d "${TMPDIR:-/tmp}/portaudio.XXXXXX")"
trap 'rm -rf -- "$work"' EXIT

git clone -q --depth 1 https://github.com/PortAudio/portaudio "$work/src"
log="$work/build.log"
if ! { cmake -S "$work/src" -B "$work/build" -DCMAKE_BUILD_TYPE=Release \
        -DPA_USE_JACK=OFF -DPA_USE_ALSA=ON -DPA_BUILD_SHARED_LIBS=ON &&
       cmake --build "$work/build" -j "$(getconf _NPROCESSORS_ONLN)"; } >"$log" 2>&1; then
    cat -- "$log" >&2
    printf 'PortAudio build failed\n' >&2
    exit 1
fi
lib="$(find "$work/build" -name 'libportaudio.so.2' | head -n 1)"
[ -n "$lib" ] || { printf 'libportaudio.so.2 was not built\n' >&2; exit 1; }
mkdir -p -- "$dest"
cp -L -- "$lib" "$dest/libportaudio.so.2"
printf 'PortAudio -> %s/libportaudio.so.2\n' "$dest"
