# Maintenance

A check to run every couple of months. Most of it is making sure the things AUD_2_SBD pulls in at build time still work the way the code expects, since nothing is pinned.

## 1. Run the checks

1. Open the Actions tab and look at the last Checks run on main. If it is older than a month, push any small change (or re-run it) so it runs against current packages.
2. If it fails, read which step:
   - **Python packages**: a package dropped a wheel for the newest Python. Find the package in the log, check its PyPI page for the Python versions it supports, and wait or swap it. If nothing else works, set `python-version` in `.github/workflows/checks.yml` and `build.yml` to the last working version for now, and put it back to `"3.x"` once the wheel exists.
   - **LSP Plugins**: the release asset names changed. Look at the latest release on the lsp-plugins GitHub page and fix the `-Linux-<arch>.7z` match in `packaging/fetch_lsp.sh`.
   - **Tests, `test_lsp_parameter_names_exist`**: LSP renamed a parameter. The error names it. Load the plugin in Python (`pedalboard.load_plugin(path, plugin_name=...)`) and print `list(plugin.parameters)` to find the new name, then fix it in the matching `aud_2_sbd/core/stage_*.py`. The plugin names themselves live in `aud_2_sbd/constants.py`.
   - **Tests, matrix**: something changed in numpy or scipy behavior. `tests/test_matrix_alignment.py` is the one that matters most: it rebuilds a 1.75% fast source with tape wobble and room noise, and must recover the speed within 50 ppm and the offset within 1 ms.
   - **Shellcheck**: fix what it says. Keep scripts clean with no warnings.

## 2. Build a test release

1. Make a release with a throwaway tag like `v0.0.0-test` (mark it pre-release), and run the Build workflow on it. See "Making a release" in README.md.
2. All four jobs should pass. If one fails:
   - **ffmpeg**: BtbN changed their file names. Check their latest release page and fix the URL in `packaging/fetch_ffmpeg.sh`.
   - **PortAudio**: the cmake options changed. Check `CMakeLists.txt` in the PortAudio repo for the current names of `PA_USE_JACK`, `PA_USE_ALSA` and `PA_BUILD_SHARED_LIBS`, and fix `packaging/build_portaudio.sh`.
   - **appimagetool**: the continuous release moved. Check the AppImage/appimagetool releases page and fix the URL in `build_appimage.sh`.
   - **Size check**: the AI AppImage hit 2 GiB, which GitHub refuses. Usually torch grew. Look for torch parts the app does not need and exclude them in the PyInstaller step.
   - **aarch64 runner**: `ubuntu-22.04-arm` is free for public repositories only. If the repo goes private, that job needs a paid runner or has to be dropped.
3. Download the standard x86_64 AppImage and run it. Make a project from any short recording, analyze it, play it, toggle A/B and Delta, export FLAC. Check the info `.txt` looks right.
4. Do the same with the AI build and run Stem rebalance on 30 seconds.
5. Delete the test release and its tag.

## 3. Check the runner image

The build and the checks run on `ubuntu-22.04` on purpose: an AppImage only starts on systems with a glibc at least as new as the one it was built on, and 22.04 has an older one than most desktops. GitHub retires old runner images. When 22.04 gets a retirement date on the GitHub Actions runner-images page, move both entries in `.github/workflows/build.yml` and the one in `checks.yml` to the next LTS, and note in changes.md and the README that the minimum glibc went up.

## 4. Check the checkout step

This repository uses SHA-256 commit IDs. When the workflows were written, `actions/checkout` initialized a SHA-1 repository and failed with "couldn't find remote ref", so both workflows check out with plain git in the "Check out (SHA-256 repository)" step. Leave it alone while it works. If GitHub changes how the workflow token authenticates git, that step is where it breaks: the error will be a 401 or 403 on the fetch line.

## 5. Updating

- Bump `APP_VERSION` in `aud_2_sbd/constants.py`. A new release bumps the minor version (1.0.0 to 1.1.0).
- Add an entry to changes.md in the usual format.
- Make the release as in README.md.

## Where things live

- Every constant (paths, plugin names, defaults, matrix tuning) is in `aud_2_sbd/constants.py`.
- `aud_2_sbd/core/` has no Qt imports and is what the tests cover. One feature per file.
- `aud_2_sbd/jobs/` runs core work off the UI thread.
- `aud_2_sbd/ui/` only draws and starts jobs.
- `packaging/` has one script per build step; `build_appimage.sh` runs them in order.
