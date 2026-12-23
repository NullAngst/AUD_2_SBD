#!/usr/bin/env bash
# Build the AUD_2_SBD AppImage for one architecture and flavor. This file owns the order of steps;
# each step is its own script under packaging/.
# Usage: bash build_appimage.sh <x86_64|aarch64> <standard|ai>
# Everything it downloads (ffmpeg, LSP Plugins, PortAudio, appimagetool, Python packages) is the
# latest version at build time. libsndfile, rubberband and metaflac are the build machine's own.
# Nothing is pinned.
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
# Packages listed in packaging/source_builds.txt go first, with pip's normal rules: a wheel when
# there is one for this machine, a source build when not. Everything else is wheels only, so a
# missing wheel fails here instead of pip trying to compile Qt on the runner.
source_pkgs=()
while read -r name flavors _; do
    case "$name" in ''|'#'*) continue ;; esac
    case ",$flavors," in
        *",$flavor,"*) source_pkgs+=("$name") ;;
    esac
done < packaging/source_builds.txt
for pkg in "${source_pkgs[@]}"; do
    if ! python3 -m pip download -q --only-binary :all: --no-deps -d "$work/wheelcheck" "$pkg" >/dev/null 2>&1 &&
       ! command -v cargo >/dev/null 2>&1; then
        printf '%s has no wheel here and needs a source build: installing a Rust toolchain\n' "$pkg"
        curl --proto '=https' -fsSL https://sh.rustup.rs | sh -s -- -y --profile minimal
        PATH="$HOME/.cargo/bin:$PATH"
        export PATH
    fi
    python3 -m pip install "$pkg"
done
reqs=(-r requirements.txt)
if [ "$flavor" = "ai" ]; then
    reqs+=(-r requirements-ai.txt)
fi
python3 -m pip install --only-binary :all: "${reqs[@]}" pyinstaller

printf '== 2. ffmpeg\n'
bash packaging/fetch_ffmpeg.sh "$arch" "$share/bin"

printf '== 3. LSP Plugins\n'
bash packaging/fetch_lsp.sh "$arch" "$share/lsp"

printf '== 4. PortAudio\n'
bash packaging/build_portaudio.sh "$share/lib"

printf '== 5. libsndfile\n'
bash packaging/bundle_libsndfile.sh "$share/lib"

printf '== 6. rubberband and metaflac\n'
bash packaging/bundle_audio_tools.sh "$share/bin" "$share/lib"

if [ "$flavor" = "ai" ]; then
    printf '== 7. Demucs models\n'
    python3 packaging/fetch_demucs_models.py "$share/demucs_models"
fi

printf '== 8. PyInstaller\n'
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
    --collect-submodules librosa --collect-data librosa --collect-data pyloudnorm \
    --collect-all llvmlite --collect-submodules numba \
    "${extra[@]}" \
    "$root/packaging/launcher.py"
cp -R -- "$work/dist/AUD_2_SBD" "$appdir/usr/bin/AUD_2_SBD"

printf '== 9. AppDir\n'
cp -- packaging/AppRun "$appdir/AppRun"
chmod +x "$appdir/AppRun"
cp -- packaging/aud_2_sbd.desktop "$appdir/aud_2_sbd.desktop"
cp -- packaging/aud_2_sbd.png "$appdir/aud_2_sbd.png"
cp -- LICENSE "$share/LICENSE"

printf '== 10. appimagetool\n'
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
