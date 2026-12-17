# Changes

2026.12.16 - Backend overhaul / UX overhaul

* Line up measures Source 1's file gaps: windows of the second recording are matched around each join of Source 1's files, a line is fitted on each side, and the difference is the audio Source 1 is missing there (core/master_gaps.py). The timeline makes room and the second recording fills it. The Line up page lists each gap
* Edits away from a file join must be a quarter second or more, have solid matches on both sides (relative to the pass), and not be explained by one smooth curve with a believable tape-speed change; every cut is re-tested on the finest pass and merged away if it no longer steps. Cuts at the source's own file joins stay
* Export writes a report laid out like the release template: per track SHA-256, which recordings play in it, loudness (LUFS and LRA) and true peak before and after the chain; Notes list the matrix, lineup, gaps, chain, leveling, output and verification
* Every exported file is read back in full and compared with the render (within dither); export stops with an error if one does not match. SHA-256 sums go in <name>.sha256
* Export page: Format field for the report, reworded report options, format and bit depth taken from the last export or the template
* Templates: File > Export template... writes <project title>-<unix time>.json with the recordings, lineup maps, gaps, blend, chain, splits and titles, tags and export settings; File > Apply template... checks it against the loaded recordings, applies it, lines up again any recording whose file lengths differ, and builds the blend
* Version 1.2.0

Reasons for changes: on a soundboard missing 4:29 at a power cut, the automatic lineup never measured the gap between its files, so the audience recording that kept rolling had nowhere to go and that part of the show would have been dropped. Measured now to within 15 ms of a hand alignment. On the same show the lineup put three false edits (61, 140 and 185 ms) into a song and its feedback jam, where the tape speed wobbled and the matches were loose; it now finds only the real one, and on the soundboard against VHS video pair it still finds both edits and all four join losses at the same accuracy (median 3.0 ms, 90% within 7.2 ms). The old info file had no checksums and nothing on what was done per track; the Runout report showed the format wanted. Templates let a blend built on MP3s be redone on the lossless files.

2026.12.14 - UX overhaul / Backend overhaul

* The window is rebuilt as five steps (Add audio, Line up, Clean up, Tracks, Export) with Back and Next; Line up is skipped for one recording
* Add audio: name, drop or choose files, one card per recording (what it is, what it was recorded on, songs or parts), Add another recording, Add more files (next disc)
* Clean up: the waveform and Play, Original and Cleaned (level matched) and Hear only what is removed stay on top; three tabs below: Fix problems, EQ, Full chain
* Fix problems: seven goal sliders (crowd, hiss, boom, mud, harsh, dull, width), each with a typed value box, starting at 0 and capped; "custom" when changed in Full chain; Suggest settings sets them, one Undo
* EQ: new Graphic EQ stage (LSP Graphic Equalizer x32, 16 Hz to 20 kHz) with a fader and value box per band over the plugin's measured curve; Parametric with a type and slider and value box for frequency, gain and Q per band, plus the interactive graph
* Hear only what is removed covers the whole cleanup (repairs and live stages, not Loudness), against the original, delay-compensated
* Tracks: split list with titles, Hear split, Paste track list, drag splits on the waveform
* Export is a page; Next becomes "Export N tracks"
* Line up: Line up automatically (place, follow, lock, build), coverage, a timing graph over the show with edits marked, edit list with Play here, Time follows, blend fill level, width and rise; Fix by hand opens the sync-pin timeline
* New dense alignment (core/dense_align.py) with spectrum-shape matching (core/spectral_match.py): wide-to-narrow passes, edit and join-loss detection, each cut placed at a blank, a file join or where the alignments trade places
* DVD VOB parts import as one stream (ffmpeg concat), so no audio frame is lost at each split
* Blend: layers widen and rise where the front goes quiet; video recordings layer by default
* LSP's multiband compressor detector tilt ("Pink BT") turned off on load
* Problem bands thresholds follow the recording's own band levels, measured on first use; suggestions cap static band changes at 3 dB
* Noise reduction defaults to hiss only (above 4 kHz, 50%)
* Delta listen compensates each stage's delay, fractions of a sample included; the rumble filter is the high half of a Linkwitz-Riley split so its delta is exactly what it cuts
* Built-in presets set the goal sliders instead of switching stages behind them
* Removed: transport bar, tracks panel, mix panel, drift graph, new project, create matrix, import and export dialogs (all replaced by the pages)

Reasons for changes: the interface still did not make it clear where to start or what to do next, the cleanup controls were stage names and raw knobs, and A/B made even slight changes sound washed out and thin. That was not the user: the multiband compressor's tilted detector plus fixed thresholds cut the bass, mud or harsh band by 10 to 20 dB nonstop on a loud recording, and delta listen played the music against a late copy of itself, so it sounded awful whatever was removed. Lining up a soundboard with VHS-sourced video failed: placement fitted one straight line per video part (up to 1.7 s off as the tape speed wandered), drift tracking only searched 40 ms around it, both video edits were missed by seconds, and it still reported 99.9% confidence. On that pair the new alignment lands within 3 ms median, 90% within 7 ms, finds both edits and all four VOB join losses, and reports 96%. Automatic song-break detection was built and dropped: on the same show it found 12 to 14 of 23 breaks with 9 to 16 false ones.

2026.12.09 - UX overhaul

* New window: one timeline with an overview strip, zoom from the whole show down to single samples, and modes along the top (Line up, Clean up, Tracks, Export)
* Line up shows track 1 over the source being lined up and plays them together through the current lineup
* Sync pin track 1 / track 2 (keys 1 and 2): pins pair up in either order, and track 2 redraws lined up after each pair
* Pin matching: track 2's side of a completed pair moves to where the music matches track 1, within 30 ms; the first pin also finds the speed
* Mark end track 1 / track 2 (Shift+1, Shift+2): song ends per source, drawn as guide lines and used as export split points; early cuts are flagged
* Trim track 2 at the cursor, nudge by 1 ms or one sample, auto place and auto drift as helpers, lock per source
* Export opens on the show's tags, then the tracks with "Verify each title", then render settings
* Drift tracking and pin matching measure delays with GCC-PHAT in place of plain cross-correlation
* Snap to transient tried and removed
* File > Add files (next disc): appends more files to a source after its existing audio, as the next disc, with originals in a "Disc N" folder
* Analysis: Apply all, and every Apply (single or all) is one Undo step
* Parametric EQ on the spectrum: each band's curve, measured from LSP's equalizer, the total curve, its own dB scale, the selected band's width and settings; wheel for Q, double-click to add a band, right-click to turn one off; band titles in the panel show each band's settings

Reasons for changes: the first interface did not make lining up sources understandable, had no trim and not enough zoom, and export never asked for tags or titles. A second disc could not be added to a project after the first import, and analysis had no way to take every suggestion at once. The EQ graph only showed a dot per band, on the spectrum's own scale, so Q and band type could not be seen. The curves are measured from LSP rather than computed from the textbook formulas, which were up to 1.7 dB off LSP's low bells, shelves and high- and low-pass bands. GCC-PHAT: on the test pair, the offset left after automatic lineup dropped from 2.16 ms median to 0.14 ms, and pins from clicks up to 20 ms off land within 0.11 ms median. Snapping each click to its own nearest attack made pins worse (15 ms median against 2 ms), since an audience tape and a soundboard show the same hit differently.

2026.12.09 - Playback fix

* The live chain runs in its own render thread, about 0.35 s ahead of the speakers; the audio callback only copies finished audio
* Live stage changes wait for the block being rendered, so a plugin is never changed mid-block
* Errors during playback are caught, shown in the status bar and written to ~/.cache/AUD_2_SBD/playback.log instead of stopping the stream
* A watchdog restarts the audio stream if it stops calling back while playing
* The repair preview is lined up with the full render when a speed correction is set
* A/B level matching measures the last 10 s heard in place of re-running the chain over 30 s

Reasons for changes: playback went silent about a second after pressing play. The chain ran inside the audio callback, which shares Python's interpreter lock with the repair render and preview, so busy moments missed the audio deadline; an exception in the callback stopped the stream without a message; and knob turns changed plugin settings while the audio thread was running them. The preview was a second off on a tape with speed correction, so playback jumped when it took over.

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
