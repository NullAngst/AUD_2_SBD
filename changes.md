# Changes

2026.12.09 - Build fix

* aarch64 AppImages build on ubuntu-24.04-arm and need glibc 2.39 on the host
* A new step picks the newest Python that every package has a wheel for on each runner, in place of "3.x"
* Python packages install from wheels only, except packages listed in packaging/source_builds.txt
* sphn, a Demucs dependency, builds from source on aarch64, where upstream has no wheels
* Demucs comes from PyPI (4.1.0 and later) in place of a git URL
* Both workflows check out the repository with plain git, initialized for SHA-256
* Checks run on ubuntu-22.04, the same image as the builds

Reasons for changes: the repository uses SHA-256 commit IDs, and actions/checkout created a SHA-1 repository, so every job failed at checkout with "couldn't find remote ref". ubuntu-latest moved to 26.04, and that image had no Ubuntu apt archive configured, so the Checks job could not install ffmpeg or the Qt libraries. After that, three of four builds failed. "3.x" picked Python 3.15, which sphn cannot build for yet. PyQt6 only publishes aarch64 wheels for glibc 2.39, so the 22.04 aarch64 runner fell back to compiling Qt and failed.

2026.12.09 - First release (1.0.0)

* Single recording cleanup: import (join or tracks), originals kept under their own names, repair chain rendered to a cache, live chain on LSP Plugins with A/B and Delta, analysis with suggested settings, presets for Cassette, DAT, Handheld recorder and Phone or video
* Fixes for blown out or missing bass, blown out or missing highs and muddy mids, plus speed, azimuth, clipping, clicks and dropouts, hum, hiss, reverb and crowd noise
* Matrix: unlimited sources, Source 1 as master, speed and drift found per source, sources lined up one at a time, steady clock taken from the most stable source, lead, layer and crossover blends, master gaps measured from later sources
* Adjusted copies of each matrix source in Adjusted AUD and Adjusted SBD folders; video files used as audio sources with a lossless audio copy
* Export to FLAC or WAV with loudness targeting, true peak limiting, dither, optional splits at manual markers, tags, and an info .txt in the release format
* Two builds, standard and AI (Demucs stem rebalance with htdemucs and htdemucs_ft bundled), for x86_64 and aarch64; external Demucs for GPU users
* GitHub Actions: checks on pushes to main and pull requests, AppImage builds by hand for an existing release
* PortAudio built without JACK and libsndfile bundled, so the AppImage needs neither on the host

Reasons for changes: first release, built from the build spec.
