# Maintenance

A check to run every couple of months. Most of it is making sure the things AUD_2_SBD pulls in at build time still work the way the code expects, since nothing is pinned.

## 1. Run the checks

1. Open the Actions tab and look at the last Checks run on main. If it is older than a month, push any small change (or re-run it) so it runs against current packages.
2. If it fails, read which step:
   - **Pick Python**: `packaging/pick_python.sh` picks the newest Python that `setup-python` offers on that runner and that every package has a wheel for. It prints why it skipped each newer version, so the log names the package holding things back. Nothing to fix unless it finds no version at all; then a package dropped its Linux wheels, and the fix is in that package's PyPI page or in `requirements.txt`. If it says it could not reach a package index, re-run the job.
   - **Python packages**: everything installs from wheels only (`--only-binary`). A failure here that Pick Python did not predict means a wheel was pulled between the two steps. Re-run.
   - **LSP Plugins**: the release asset names changed. Look at the latest release on the lsp-plugins GitHub page and fix the `-Linux-<arch>.7z` match in `packaging/fetch_lsp.sh`.
   - **Tests, `test_lsp_parameter_names_exist`**: LSP renamed a parameter. The error names it. Load the plugin in Python (`pedalboard.load_plugin(path, plugin_name=...)`) and print `list(plugin.parameters)` to find the new name, then fix it in the matching `aud_2_sbd/core/stage_*.py`. The plugin names themselves live in `aud_2_sbd/constants.py`.
   - **Tests, matrix**: something changed in numpy or scipy behavior. `tests/test_matrix_alignment.py` rebuilds a 1.75% fast source with tape wobble and room noise, and must recover the speed within 50 ppm and the offset within 1 ms. `tests/test_dense_align.py` gives a far-mic follower with wobble, an edit and a placement half a second off, and the aligner must find the edit at its blank and stay within 15 ms.
   - **Tests, `tests/test_master_gaps.py`**: the gap measurement must find a 30 s hole between two Source 1 files to within 50 ms, and the edit rules must leave a smooth tape-speed swell and a step seen only through loose matches as one segment while still cutting a real 0.6 s edit. If a numpy or scipy change breaks these, look at `scan_rows` and `_line` in `aud_2_sbd/core/master_gaps.py` and `is_bend`, `solid_sides` and `confirm_cuts` in `aud_2_sbd/core/dense_align.py`.
   - **Tests, `test_export_writes_verified_report`**: a full export of a tiny project must write files whose SHA-256 sums match the report and the `.sha256` file, read every file back, and list each track. A soundfile or libsndfile update that changes how FLAC decodes would show here first.
   - **Tests, `tests/test_project_template.py`**: templates must carry maps, gaps, marks and settings to a copy whose files are slightly longer at their ends. If this fails after changing the project format, update `build` and `apply` in `aud_2_sbd/core/project_template.py` together, and bump `VERSION` there if old templates can no longer be read.
   - **Tests, `test_multiband_detector_is_not_tilted`**: LSP renamed the multiband compressor's `envelope_boost` parameter or its "None" value. Without that setting every Problem bands threshold acts 9 to 21 dB too low. Find the new name as above and fix `LSP_LOAD_DEFAULTS` in `aud_2_sbd/constants.py`.
   - **Tests, `test_graphic_eq_moves_its_band`**: LSP renamed the graphic equalizer's band parameters (`band_gain_1k_db` and so on). Fix `key()` in `aud_2_sbd/core/stage_graphic_eq.py`.
   - **Shellcheck**: fix what it says. Keep scripts clean with no warnings.

## 2. Build a test release

1. Make a release with a throwaway tag like `v0.0.0-test` (mark it pre-release), and run the Build workflow on it. See "Making a release" in README.md.
2. All four jobs should pass. If one fails:
   - **ffmpeg**: BtbN changed their file names. Check their latest release page and fix the URL in `packaging/fetch_ffmpeg.sh`.
   - **PortAudio**: the cmake options changed. Check `CMakeLists.txt` in the PortAudio repo for the current names of `PA_USE_JACK`, `PA_USE_ALSA` and `PA_BUILD_SHARED_LIBS`, and fix `packaging/build_portaudio.sh`.
   - **appimagetool**: the continuous release moved. Check the AppImage/appimagetool releases page and fix the URL in `build_appimage.sh`.
   - **Size check**: the AI AppImage hit 2 GiB, which GitHub refuses. Usually torch grew. Look for torch parts the app does not need and exclude them in the PyInstaller step.
   - **aarch64 runner**: `ubuntu-22.04-arm` is free for public repositories only. If the repo goes private, that job needs a paid runner or has to be dropped.
3. Download the standard x86_64 AppImage and run it. Make a project from any short recording, press Suggest settings, play it, toggle Original and Cleaned and "Hear only what is removed" (it should be quiet with nothing set), move a graphic EQ fader and watch the curve, export FLAC. Check the info `.txt` looks right.
4. If you have two recordings of one show, run Line up automatically on them and play a couple of the listed edits.
5. Do the same with the AI build and run Stem rebalance on 30 seconds.
6. Delete the test release and its tag.

## 3. Check the runner image

The x86_64 build and the checks run on `ubuntu-22.04`, and the aarch64 build on `ubuntu-24.04-arm`, on purpose: an AppImage only starts on systems with a glibc at least as new as the one it was built on, and 22.04 has an older one than most desktops. aarch64 sits on 24.04 because PyQt6 only publishes aarch64 wheels for glibc 2.39 and up; when PyQt6 raises that, the aarch64 runner has to follow, and the README's glibc line with it. GitHub retires old runner images. When 22.04 gets a retirement date on the GitHub Actions runner-images page, move both entries in `.github/workflows/build.yml` and the one in `checks.yml` to the next LTS, and note in changes.md and the README that the minimum glibc went up.

## 4. Check the checkout step

This repository uses SHA-256 commit IDs. When the workflows were written, `actions/checkout` initialized a SHA-1 repository and failed with "couldn't find remote ref", so both workflows check out with plain git in the "Check out (SHA-256 repository)" step. Leave it alone while it works. If GitHub changes how the workflow token authenticates git, that step is where it breaks: the error will be a 401 or 403 on the fetch line.

## 5. Check the source builds

`packaging/source_builds.txt` lists the packages allowed to compile on the runner when they have no wheel there. Today that is `sphn` (a Demucs dependency with no Linux aarch64 wheels), which the aarch64 AI build compiles with Rust in about two minutes. Look at its PyPI page: once it ships `manylinux_*_aarch64` wheels, delete its line. If the aarch64 AI job fails while compiling it, the log shows the Rust error, most often a missing system library that belongs in the "System packages" step of `build.yml`.

## 6. Updating

- Bump `APP_VERSION` in `aud_2_sbd/constants.py`. A new release bumps the minor version (1.0.0 to 1.1.0).
- Add an entry to changes.md in the usual format.
- Make the release as in README.md.

## Where things live

- Every constant (paths, plugin names, defaults, matrix tuning) is in `aud_2_sbd/constants.py`.
- `aud_2_sbd/core/` has no Qt imports and is what the tests cover. One feature per file.
- `aud_2_sbd/jobs/` runs core work off the UI thread.
- `aud_2_sbd/ui/` only draws and starts jobs.
- `packaging/` has one script per build step; `build_appimage.sh` runs them in order.
