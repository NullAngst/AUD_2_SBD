#!/usr/bin/env bash
# Build the AUD_2_SBD AppImage for one architecture and flavor. This file owns the order of steps;
# each step is its own script under packaging/.
# Usage: bash build_appimage.sh <x86_64|aarch64> <standard|ai>
# Everything it downloads (ffmpeg, LSP Plugins, PortAudio, appimagetool, Python packages) is the
# latest version at build time. Nothing is pinned.
set -euo pipefail
export LC_ALL=C

usage() {
    printf 'Usage: bash build_appimage.sh <x86_64|aarch64> <standard|ai>\n' >&2
    exit 1
}

[ "$#" -eq 2 ] || usage
arch="$1"
flavor="$2"
case "$arch" in
    x86_64|aarch64) ;;
    *) usage ;;
esac
case "$flavor" in
    standard) app_name="AUD_2_SBD" ;;
    ai) app_name="AUD_2_SBD_AI" ;;
    *) usage ;;
esac

missing=""
for cmd in python3 curl wc; do
    command -v "$cmd" >/dev/null 2>&1 || missing="$missing $cmd"
done
if [ -n "$missing" ]; then
    printf 'Missing commands:%s\n' "$missing" >&2
    exit 1
fi

root="$(cd "$(dirname "$0")" && pwd)"
cd "$root" || exit 1
work="$(mktemp -d "${TMPDIR:-/tmp}/aud2sbd_build.XXXXXX")"
trap 'rm -rf -- "$work"' EXIT

appdir="$work/AppDir"
share="$appdir/usr/share/aud_2_sbd"
mkdir -p -- "$share/bin" "$share/lib" "$share/lsp" "$appdir/usr/bin"

printf '== 1. Python packages (%s)\n' "$flavor"
python3 -m pip install --upgrade pip
python3 -m pip install -r requirements.txt pyinstaller
if [ "$flavor" = "ai" ]; then
    python3 -m pip install -r requirements-ai.txt
fi

printf '== 2. ffmpeg\n'
bash packaging/fetch_ffmpeg.sh "$arch" "$share/bin"

printf '== 3. LSP Plugins\n'
bash packaging/fetch_lsp.sh "$arch" "$share/lsp"

printf '== 4. PortAudio\n'
bash packaging/build_portaudio.sh "$share/lib"

printf '== 5. libsndfile\n'
bash packaging/bundle_libsndfile.sh "$share/lib"

if [ "$flavor" = "ai" ]; then
    printf '== 6. Demucs models\n'
    python3 packaging/fetch_demucs_models.py "$share/demucs_models"
fi

printf '== 7. PyInstaller\n'
extra=()
if [ "$flavor" = "ai" ]; then
    extra=(--collect-all demucs --collect-submodules torch --collect-data torch --collect-all torchaudio)
fi
python3 -m PyInstaller --noconfirm --clean --onedir --name AUD_2_SBD \
    --distpath "$work/dist" --workpath "$work/pyi" --specpath "$work" \
    --paths "$root" \
    --collect-submodules aud_2_sbd \
    --collect-all pedalboard \
    --collect-all sounddevice --hidden-import _sounddevice \
    --collect-all soundfile \
    --collect-data librosa --collect-data pyloudnorm \
    "${extra[@]}" \
    "$root/packaging/launcher.py"
cp -R -- "$work/dist/AUD_2_SBD" "$appdir/usr/bin/AUD_2_SBD"

printf '== 8. AppDir\n'
cp -- packaging/AppRun "$appdir/AppRun"
chmod +x "$appdir/AppRun"
cp -- packaging/aud_2_sbd.desktop "$appdir/aud_2_sbd.desktop"
cp -- packaging/aud_2_sbd.png "$appdir/aud_2_sbd.png"
cp -- LICENSE "$share/LICENSE"

printf '== 9. appimagetool\n'
curl -fsSL -o "$work/appimagetool" \
    "https://github.com/AppImage/appimagetool/releases/download/continuous/appimagetool-${arch}.AppImage"
chmod +x "$work/appimagetool"
out="$root/${app_name}-${arch}.AppImage"
ARCH="$arch" "$work/appimagetool" --appimage-extract-and-run "$appdir" "$out"

size="$(wc -c < "$out")"
limit=2147483648
printf 'Built %s (%s bytes)\n' "$out" "$size"
if [ "$size" -ge "$limit" ]; then
    printf '%s is 2 GiB or more: GitHub will not accept it as a release file.\n' "$out" >&2
    exit 1
fi
