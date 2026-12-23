#!/usr/bin/env bash
# Copy the build system's rubberband and metaflac into a folder, and the libraries they link into
# another, so the AppImage can stretch a song onto another show and write ReplayGain without either
# installed on the host.
# Usage: bash packaging/bundle_audio_tools.sh <bin_dir> <lib_dir>
# lib_dir has to be ../lib as seen from bin_dir, since that is where the tools look afterwards.
# Core system libraries (libc, libm, libstdc++, ...) are left to the host, like in bundle_libsndfile.sh.
set -euo pipefail
export LC_ALL=C

[ "$#" -eq 2 ] || { printf 'Usage: bash packaging/bundle_audio_tools.sh <bin_dir> <lib_dir>\n' >&2; exit 1; }
bin="$1"
lib="$2"

missing=""
for cmd in rubberband metaflac ldd patchelf awk grep; do
    command -v "$cmd" >/dev/null 2>&1 || missing="$missing $cmd"
done
[ -z "$missing" ] || { printf 'Missing commands:%s\n' "$missing" >&2; exit 1; }

mkdir -p -- "$bin" "$lib"
[ "$(cd "$bin/../lib" 2>/dev/null && pwd -P)" = "$(cd "$lib" && pwd -P)" ] || {
    printf '%s is not ../lib of %s\n' "$lib" "$bin" >&2
    exit 1
}

skip='^(linux-vdso|ld-linux|libc\.so|libm\.so|libdl\.so|libpthread\.so|librt\.so|libgcc_s\.so|libstdc\+\+\.so)'
for tool in rubberband metaflac; do
    src="$(command -v "$tool")"
    cp -L -- "$src" "$bin/$tool"
    chmod +x "$bin/$tool"
    ldd "$src" | awk '$2 == "=>" && $3 ~ /^\// { print $1, $3 }' | while read -r name path; do
        if printf '%s\n' "$name" | grep -Eq "$skip"; then
            continue
        fi
        [ -e "$lib/$name" ] || cp -L -- "$path" "$lib/$name"
        # literal $ORIGIN on purpose: the loader expands it to the library's own folder
        # shellcheck disable=SC2016
        patchelf --set-rpath '$ORIGIN' "$lib/$name"
    done
    # shellcheck disable=SC2016
    patchelf --set-rpath '$ORIGIN/../lib' "$bin/$tool"
    "$bin/$tool" --version >/dev/null 2>&1 || { printf '%s does not start from the bundle\n' "$tool" >&2; exit 1; }
done
printf 'rubberband and metaflac -> %s\n' "$bin"
