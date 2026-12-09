# AUD_2_SBD

AUD_2_SBD is a Linux app that makes audience concert recordings (cassette, DAT or modern digital) sound closer to a soundboard capture, and lines up several sources of the same show into one matrix.

It fixes the usual audience tape problems: blown out or missing bass, blown out or missing highs, and muddy mids, plus hiss, hum, clicks, clipping, wrong speed and crowd noise. Every stage has fine controls, and you hear changes live.

## Prerequisites

- A 64-bit Linux desktop, x86_64 or aarch64. The x86_64 AppImages need glibc 2.35 or newer (Ubuntu 22.04, Debian 12, Fedora 36 and later). The aarch64 AppImages need glibc 2.39 or newer (Ubuntu 24.04, Debian 13, Fedora 40 and later), since that is the oldest glibc PyQt6 builds its aarch64 wheels for. Check yours with `ldd --version`.
- ALSA, which every desktop has. PipeWire and PulseAudio both work through it.
- For the X11 session only: `libxcb-cursor0` (or whichever name your distro uses, `xcb-util-cursor` on openSUSE and Arch). Wayland needs nothing extra.
- A few GB free per hour of audio for the repair cache in `~/.cache/AUD_2_SBD/`.
- For the AI build: patience, since Demucs on a CPU runs slower than real time. GPU users can point it at their own Demucs install, see "Stem separation on a GPU" below.

ffmpeg, LSP Plugins, PortAudio and libsndfile ship inside the AppImage, so you do not need them installed.

## Which build

- `AUD_2_SBD-x86_64.AppImage` / `AUD_2_SBD-aarch64.AppImage`: everything except AI stem separation. Smaller and starts faster.
- `AUD_2_SBD_AI-x86_64.AppImage` / `AUD_2_SBD_AI-aarch64.AppImage`: adds the Stem rebalance stage (Demucs, with the `htdemucs` and `htdemucs_ft` models bundled). Several hundred MB bigger.

The two builds open the same projects. A project that uses Stem rebalance opens in the standard build with that stage skipped. Its settings stay in the project for when you open it in the AI build again.

## Install

1. Download the AppImage for your machine from the Releases page.
2. Make it executable: `chmod +x AUD_2_SBD-x86_64.AppImage` (or whichever file you downloaded).
3. Run it: `./AUD_2_SBD-x86_64.AppImage`. You can also pass a project folder to open it directly.

## The window

One timeline in the middle, the controls for the current mode on the right, transport at the bottom. Modes along the top: Line up (matrix projects only), Clean up, Tracks, and Export.

- Zoom from the whole show down to single samples with the Zoom slider, Ctrl+wheel (zooms where the pointer is), or + and -. Z fits the whole show. The strip at the very top is the whole show; click or drag it to move around.
- The wheel or a plain drag scrolls. A click puts the playhead there. Drag on the ruler to set a loop region. Shift+drag in a lane to select a stretch (a noise profile, a range missing from Source 1).

## Cleaning up one recording

1. File > New project. Give it a name, which becomes the folder `~/Music/AUD_2_SBD/<name>/`.
2. Import your file or files. With several files (tape sides, DAT tracks) pick either "Join" to butt them together into one continuous file, with no crossfade, or "Tracks" to keep them as separate tracks.
3. AUD_2_SBD copies your originals into the project folder under their own file names, and never touches them again. For a set on more than one disc, import disc 1, then File > Add files (next disc) (Ctrl+Shift+I) for disc 2, and so on. Each disc goes on right after the one before, with no gap and no crossfade; everything already placed keeps its position. A split marker goes at the start of each new disc, the tags and info file list it as its own disc, and its originals go in a `Disc 2/` folder (or whichever number) so files named the same on both discs do not collide. In a matrix, pick which source the files belong to. Video files count as audio sources: the audio stream is copied losslessly into a `.mka`, the video is not copied.
4. Pick a preset that matches the source: Cassette, DAT, Handheld recorder, or Phone or video. Or start from nothing.
5. In Clean up, press "Analyze and suggest settings". It reads the recording and suggests settings for every stage: speed, azimuth, clipping, dropouts, hum, noise, and a tonal target. Apply the ones you want one at a time, or Apply all. Each Apply, and Apply all as a whole, is one Undo step.
6. Work down the chain on the right. The first group, from Channel tools to Dereverb, renders to the cache since those stages are too heavy for real time. The second group, from Rumble filter to Loudness, plays live. The spectrum under the timeline shows original, processed and target. With the Parametric EQ, every band draws its real curve (measured from the equalizer itself) on its own dB scale, with the whole EQ as a bold line: drag a point for frequency and gain, use the wheel over it for Q (Shift for fine steps), double-click empty space to add a band, right-click a point to turn it off. Clicking a point opens that band in the panel, and the panel lists every band's settings in its titles.
7. Use A/B to compare with the original at matched loudness, and Delta to hear only what a stage removes. If Delta plays music, that stage is eating music.
8. In Tracks, mark where songs end (Shift+1 at the playhead) or where tracks start (M). Each becomes a split point. Titles go in the track list; drag a flag on the ruler to move it.
9. Export (Ctrl+E). It opens on the show's tags (artist, date, venue, city, source, lineage, notes), then the tracks, then the render settings. With "Verify each title" on, "Play next unverified" plays the first seconds of each track so you can confirm or fix its title. Pick FLAC or WAV, bit depth and sample rate. The output gets the name you set, `Edit` by default, next to your originals.

Export also writes an info `.txt` in the usual release format, with the tracklist grouped by disc and per-track times.

### The chain

Repair stages (rendered once, cached): Channel tools, Speed and pitch, Azimuth, Declip, Declick and dropouts, Hum, Noise reduction, Stem rebalance (AI build only), Dereverb.

Live stages (real time): Rumble filter, Problem bands, Parametric EQ, Reference match, Enhance, De-esser, Crowd tamer, Stereo, Compression, Loudness.

Loudness defaults to -14 LUFS integrated with a -1 dBTP true peak ceiling. Export measures twice and corrects after the limiter, so the file lands on target.

## Matrix: lining up several sources

A matrix mixes a soundboard with one or more audience recordings (or video audio) of the same show. AUD_2_SBD handles the speed differences and the drift between them.

1. File > Create Matrix. Add a slot per source and set its type: SBD, AUD, DAT, Video or Other. Source 1 is the master, and an SBD goes there by default. There is no limit on sources.
2. Import files into each slot. Each source keeps its originals in its own `Source N` folder.
3. Line up mode shows track 1 (the timeline, Source 1) over track 2 (the source you are lining up, picked at the top of the panel). Solo 1, Solo 2 and Both pick what you hear; Both plays them together through the current lineup.
4. Find the same hit in both lanes. Zoom in close. Click it on lane 1 and press 1 (Sync pin track 1). Click it on lane 2 and press 2 (Sync pin track 2). Either order works; a pin waiting for its other half is drawn dashed.
5. When a pair is complete, track 2's side moves (at most 30 ms) to where the music around it best matches track 1, so a click a few milliseconds off still lands on the hit. The status bar says how far it moved. On the first pin this also finds the speed. Untick "Fine-tune track 2's pin" in the panel to keep pins exactly where you click.
6. Lane 2 redraws lined up as soon as a pair is complete. Add more pins along the show wherever it drifts: the speed between each pair of pins comes from the pins. Pins that would need more than 5% speed change between them are treated as a cut or tape flip, not drift. Pins that cross each other are flagged.
7. Mark where songs end with Shift+1 (track 1) and Shift+2 (track 2). These are not sync points, since a source may cut a song early. They draw as guide lines across the timeline, and become the export's split points. A song where a source cut early is flagged in the track list.
8. Helpers: Auto place makes a first guess from the audio before any pins. Auto drift follows the tape's wobble between your pins and keeps the pins where they are. [ and ] nudge the cursor 1 ms; Shift+[ and Shift+] nudge one sample. Trim drops audio before or after the cursor on track 2 (tuning, tape leader).
9. Lock the source, then pick the next one. The Mix tab sets how sources combine. Lead takes the master and fills its gaps from the next source with a matched EQ and level. Layer adds an audience source under the master for room sound (default -10 dB, high-passed at 120 Hz, 5 ms later). Crossover takes lows from one source and highs from another. Build matrix renders it.
10. The timeline runs on the steadiest clock among your sources, which is the one whose speed varies least. A soundboard recorded on a drifting deck does not drag the others around.
11. Export as usual. Adjusted copies of each source, lined up to the matrix timeline, go to `Adjusted AUD/Source N/` and `Adjusted SBD/Source N/` (video sources count as AUD). Use them in another editor if you want.

When the master comes in parts with unknown gaps between them (a video in parts, a tape flip), a later source that plays straight through the gap measures it for you (Mix tab).

## Stem separation on a GPU

The AI build runs Demucs on the CPU. If you have a GPU and your own Demucs install (with CUDA or ROCm PyTorch), open Preferences > Demucs and choose External. Give it the command (`demucs` by default) and, optionally, a Python environment to activate. AUD_2_SBD then calls your install for the Stem rebalance stage and reads the stems back. The Test button checks the command works before you render. This setting is in the AI build, since the standard build does not show the Stem rebalance stage.

## Project folder

```
~/Music/AUD_2_SBD/<project>/
  project.json         settings, chain, markers, tags
  <your original files, names unchanged>
  Edit.flac            the output (your name, FLAC or WAV)
  Edit.txt             info file
  Source 2/ ...        matrix only: originals of the other sources
  Adjusted AUD/ ...    matrix only: lined up copies
  Adjusted SBD/ ...
```

The repair cache lives in `~/.cache/AUD_2_SBD/` and can be deleted any time. It is rebuilt when needed. Preferences sets a size limit (50 GB by default).

## Checking a tape pair from the command line

`tools/check_reference_pair.py` measures an audience file against a soundboard of the same show, without the GUI: speed difference, start offset, drift spread, and the band by band level difference. Handy before you start a session, or to check matrix changes against a pair you know.

```
python3 tools/check_reference_pair.py aud.flac sbd.flac
```

## Running from source

1. Install Python 3, ffmpeg, PortAudio and libsndfile from your package manager. I use apt, so in my case: `sudo apt install python3-venv ffmpeg libportaudio2 libsndfile1`. It depends on your system.
2. Install LSP Plugins (VST3) into `~/.vst3/` or `/usr/lib/vst3/`, or set `AUD_2_SBD_LSP_VST3` to the `lsp-plugins.vst3` folder.
3. Create a venv and install the packages: `python3 -m venv .venv && . .venv/bin/activate && pip install -r requirements.txt`.
3.5. For stem separation also run `pip install -r requirements-ai.txt`.
4. Start it: `python3 -m aud_2_sbd.main`.
5. Run the tests: `pip install pytest && QT_QPA_PLATFORM=offscreen python3 -m pytest -q tests`.

## Building the AppImage yourself

`bash build_appimage.sh x86_64 standard` (or `aarch64`, or `ai`). It needs cmake, a C compiler, patchelf, 7z, the ALSA headers and libsndfile on the build machine, plus pkg-config and the Opus headers for an aarch64 AI build (a Rust toolchain is installed if one is missing). Python packages install from wheels only, except the few listed in `packaging/source_builds.txt`. Run it with the Python that `bash packaging/pick_python.sh <flavor>` prints. Each step is its own script in `packaging/`, and `build_appimage.sh` runs them in order. Everything it pulls (ffmpeg, LSP Plugins, PortAudio, appimagetool, Python packages) is the latest at build time.

## Making a release

1. On GitHub, go to Releases and click "Draft a new release".
2. Create a new tag there, like `v1.1.0`, fill in the notes, and publish it.
3. Go to Actions and click the Build workflow.
4. Click Run workflow. Under "Use workflow from", pick the tag you just made, NOT a branch.
5. Run it. It builds all four AppImages (x86_64 and aarch64, standard and AI) from that tag and attaches them to that release. Running it again on the same tag replaces the files.

If you pick a branch, or a tag with no release yet, the workflow stops right away and says which.

## Limits

- No video playback. Video files are audio sources only.
- Split markers are manual. There is no automatic song detection.
- Stem rebalance on CPU is slow: plan on several times the recording's length.
- A matrix source with long stretches of different material (a tape that cuts away to another song) needs a sync pin by hand at the cut.

Now you have an app that takes a rough audience tape, fixes what it can, lines it up with any other sources of the show, and writes a tagged file and info sheet ready to share. Tinker with the chain as you see fit.

## License

GPL-3.0. See LICENSE.
