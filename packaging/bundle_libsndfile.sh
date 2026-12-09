#!/usr/bin/env bash
# Copy the build system's libsndfile and the codec libraries it links into a folder, and point their
# RUNPATH at that folder, so LSP Plugins works on hosts without libsndfile.
# Usage: bash packaging/bundle_libsndfile.sh <dest_dir>
# Core system libraries (libc, libm, libstdc++, ...) are left to the host, since bundling them breaks
# more systems than it fixes.
set -euo pipefail
export LC_ALL=C

[ "$#" -eq 1 ] || { printf 'Usage: bash packaging/bundle_libsndfile.sh <dest_dir>\n' >&2; exit 1; }
dest="$1"

missing=""
for cmd in ldconfig ldd patchelf awk grep; do
    command -v "$cmd" >/dev/null 2>&1 || missing="$missing $cmd"
done
[ -z "$missing" ] || { printf 'Missing commands:%s\n' "$missing" >&2; exit 1; }

src="$(ldconfig -p | awk '$1 == "libsndfile.so.1" { print $NF; exit }')"
[ -n "$src" ] || { printf 'libsndfile.so.1 is not installed on the build system\n' >&2; exit 1; }

mkdir -p -- "$dest"
skip='^(linux-vdso|ld-linux|libc\.so|libm\.so|libdl\.so|libpthread\.so|librt\.so|libgcc_s\.so|libstdc\+\+\.so)'
cp -L -- "$src" "$dest/libsndfile.so.1"
ldd "$src" | awk '$2 == "=>" && $3 ~ /^\// { print $1, $3 }' | while read -r name path; do
    if printf '%s\n' "$name" | grep -Eq "$skip"; then
        continue
    fi
    cp -L -- "$path" "$dest/$name"
done
for f in "$dest"/*.so*; do
    # literal $ORIGIN on purpose: the loader expands it to the library's own folder
    # shellcheck disable=SC2016
    patchelf --set-rpath '$ORIGIN' "$f"
done
printf 'libsndfile and codecs -> %s\n' "$dest"
