# AUD_2_SBD

AUD_2_SBD is a Linux app that makes audience concert recordings (cassette, DAT or modern digital) sound closer to a soundboard capture. It lines up several recordings of the same show into one matrix, and it can fill out a thin recording of one show with recordings of other shows from the same tour, song by song.

It fixes the usual audience tape problems: blown out or missing bass, blown out or missing highs, and muddy mids, plus hiss, hum, clicks, clipping, wrong speed and crowd noise. Every stage has fine controls, and you hear changes live. At the end it writes a tagged release, laid out as CDs if you want.

## Prerequisites

- A 64-bit Linux desktop, x86_64 or aarch64. The x86_64 AppImages need glibc 2.35 or newer (Ubuntu 22.04, Debian 12, Fedora 36 and later). The aarch64 AppImages need glibc 2.39 or newer (Ubuntu 24.04, Debian 13, Fedora 40 and later), since that is the oldest glibc PyQt6 builds its aarch64 wheels for. Check yours with `ldd --version`.
- ALSA, which every desktop has. PipeWire and PulseAudio both work through it.
- For the X11 session only: `libxcb-cursor0` (or whichever name your distro uses, `xcb-util-cursor` on openSUSE and Arch). Wayland needs nothing extra.
- Free disk space for the working files in `~/.cache/AUD_2_SBD/`: about 3 GB per hour of show for one recording, about 10 GB per hour for a blend of two while it is being built. Most of it is given back when the blend is done.
- For the AI build: patience, since Demucs on a CPU runs slower than real time. GPU users can point it at their own Demucs install, see "Stem separation on a GPU" below.

ffmpeg, LSP Plugins, PortAudio, libsndfile, rubberband and metaflac ship inside the AppImage, so you do not need them installed.

## Which build

- `AUD_2_SBD-x86_64.AppImage` / `AUD_2_SBD-aarch64.AppImage`: everything except AI stem separation. Smaller and starts faster.
- `AUD_2_SBD_AI-x86_64.AppImage` / `AUD_2_SBD_AI-aarch64.AppImage`: adds the Stem rebalance stage (Demucs, with the `htdemucs` and `htdemucs_ft` models bundled). Several hundred MB bigger.

The two builds open the same projects. A project that uses Stem rebalance opens in the standard build with that stage skipped. Its settings stay in the project for when you open it in the AI build again.

## Install

1. Download the AppImage for your machine from the Releases page.
2. Make it executable: `chmod +x AUD_2_SBD-x86_64.AppImage` (or whichever file you downloaded).
3. Run it: `./AUD_2_SBD-x86_64.AppImage`. You can also pass a project folder to open it directly.

## The window

Five steps across the top: Add audio, Line up, Clean up, Tracks and Export. Each step shows a line of where it stands, and Back and Next at the bottom walk through them in order. Line up is skipped when there is only one recording. You can click any step to go straight to it.

Keys that work everywhere: Space plays and pauses, B switches Original and Cleaned, L toggles the loop, M adds a split at the playhead, D toggles "Hear only what is removed", + and - zoom the waveform, Z fits the whole show, Ctrl+Z undoes.

On a waveform, a click puts the playhead there, Shift+drag selects a stretch (a loop, or a noise profile), Ctrl+wheel zooms where the pointer is, and the strip on top is the whole show.

## Cleaning up one recording

1. **Add audio.** Name the project, which becomes the folder `~/Music/AUD_2_SBD/<name>/`. Drop the files on the window, or choose files or a folder. Say what the recording is (audience, soundboard, video), what it was recorded on (cassette, DAT, handheld recorder, phone or video, or not sure), and whether the files are songs, one per file, or parts of one long recording. Import and continue copies your originals into the project folder under their own names and never touches them again. A DVD's VOB parts are read as one stream, so nothing is lost at the 1 GB splits. Video audio is copied losslessly into a `.mka`; the video itself is not copied.
2. More discs later: on Add audio, "Add more files to this recording (next disc)" puts disc 2 right after disc 1, with no gap and no crossfade. Everything already placed keeps its position, a split goes at the start of the new disc, and its originals go in a `Disc 2/` folder.
3. **Clean up.** The waveform, Play, Original and Cleaned sit on top and stay there while you work, so you can listen while you adjust. Original plays at the cleaned version's loudness, so louder never sounds better. "Hear only what is removed" plays the cleaned version minus the original, delay-compensated sample for sample. If it has music in it, something is set too hard. The line under it lists what you have changed.
4. **Fix problems** has a slider and a number box per problem: Crowd noise, Tape hiss, Boomy bass, Muddy mids, Harsh highs, Dull highs and Stereo width. Each starts at 0, which leaves the sound untouched, and each is capped so it cannot hollow out the music. Band cuts act only on the loud moments of that band, measured from your recording, and hiss reduction stays above 4 kHz. Drag a slider, or click its number and type. "Suggest settings" analyzes the recording and sets the sliders; one Undo takes it back.
5. **EQ** has two modes on one curve. Graphic has 32 bands, 16 Hz to 20 kHz, each with a fader and a number box; neighboring bands blend, so the curve shows what you will hear. Parametric has up to 16 bands, each with a type and a slider and number box for frequency, gain and Q. On its graph, drag a point for frequency and gain, use the wheel over it for Q (Shift for fine steps), double-click to add a band, right-click to turn one off. Flat resets the EQ you are looking at.
6. **Full chain** has every stage and every knob, with delta listen per stage. A slider whose stage you change there reads "custom" until you move it again.
7. **Tracks.** Each track starts at a split. "Add split at playhead" (M) adds one, dragging a split on the waveform moves it, and Hear split plays the seconds around it. Type titles in the table, or "Paste track list" (numbers and times at either end of a line are dropped).
8. **Export.** The show's tags (artist, date, venue, city, source, lineage, notes), then the tracks, then the files. With "Verify each title" on, "Play next unverified" plays the first seconds of each track so you can confirm or fix its title. Pick FLAC or WAV, bit depth and sample rate. The output gets the name you set, `Edit` by default, next to your originals, with an info `.txt` in the usual release format.

### The chain

Repair stages (rendered once, cached): Channel tools, Speed and pitch, Azimuth, Declip, Declick and dropouts, Hum, Noise reduction, Stem rebalance (AI build only), Dereverb.

Live stages (real time): Rumble filter, Problem bands, Graphic EQ, Parametric EQ, Reference match, Enhance, De-esser, Crowd tamer, Stereo, Compression, Loudness.

Loudness defaults to -14 LUFS integrated with a -1 dBTP true peak ceiling. Export measures twice and corrects after the limiter, so the file lands on target.

Problem bands sets its thresholds from your recording's own band levels, measured the first time a band is used (or with Measure in Full chain). "Tame loud" at 0 acts on the loudest tenth of the show in that band; raise "Acts past usual level by" to act on less.

## Recording cards

Each imported recording gets a card on Add audio with what was measured from it: noise floor, stereo width, bandwidth, clipping, and a word for its condition (clean, muffled, squashed, and so on). It sets how much that recording counts as a layer when several have the same song. Change "Weight as a layer" if you hear it differently.

- **What is it?** is free text. The report uses it as you typed it.
- **Dates and formats** are checked. Two different dates in the file names or tags, or an MP3 dressed up as FLAC, gets a warning on the page.
- **In-ear feeds** often carry the 19 kHz tone of the radio link. "Filter the 19 kHz tone" takes it out, and only it.
- **Redraw clipped peaks** draws a rounded top where the wave was cut off. That is an estimate, not a recovery.
- **Already a finished release** keeps the release EQ off when it is ticked on every recording, since the same EQ would go on twice.
- **Pitch per file** measures each file against Recording 1. One tape can run at two speeds, so each file gets its own number. Tick the ones to correct.

## Track repairs

For files that arrived badly cut: "Repairs" on a card or on Tracks. You can split a file in two, join two files, or cut a stretch out, with a crossfade. A split can look for the quietest spot in a range. Your original files are never touched, every repair is listed in the report, and each one can be taken back.

"Load track points" on Tracks reads split points and titles from a cue sheet, an Audacity label file, a Kdenlive project or a plain list of times.

## Several recordings of one show

A blend puts a soundboard in front and fills the room and the gaps from an audience recording or a video of the same show. AUD_2_SBD handles the speed differences, the drift and any edits between them.

1. On Add audio, add one card per recording with "Add another recording". Recording 1 plays in front. Put the soundboard there.
2. **Line up**, then "Line up automatically". Each recording is placed against Recording 1, then followed through the whole show. If Recording 1 comes in several files, the second recording first checks every join between them for audio Recording 1 never had (a power cut, a tape flip) and makes room for it, so that stretch plays from the second recording instead of being dropped. The edit list shows each gap found. It searches wide first and then narrower, and matches by the shape of the spectrum, which works even on a distant camera mic or a wobbly tape whose waveform never matches the board. It splits the lineup wherever the timing steps and stays stepped: an edit in either recording (a quarter second or more, with solid matches on both sides, and a step no smooth tape-speed change could make), or audio lost at a file join. Each cut lands at a blank in the recording that was cut, at a file join, or where the two alignments trade places.
3. The page shows how much of the show it checked and found holding, a graph of the timing over the show (slow curves are tape speed wander, dashed lines are edits), and a list of edits with Play here.
4. "Time follows" picks the recording whose clock the finished audio runs on: the video, if the audio goes back on it, or the steadiest recording automatically.
5. Pick where the others go. "Under the front" lays them beneath Recording 1. "Around the front, as its room" is for a dry front, such as an in-ear feed: the audience recordings give it the hall, the width and the crowd, and stay out of the way of the voice. The page says so when Recording 1 looks dry.
5.5. Blend: the fill level under the front, how wide the fill is, and how far it rises where the front goes quiet, such as between songs. Next builds the blend, and Clean up, Tracks and Export work on it.
6. "Fix by hand" opens the two-lane timeline with sync pins for a stretch the automatic lineup cannot hear: click the same hit on each lane, press 1 and 2, and track 2 redraws lined up. Shift+1 and Shift+2 mark song ends, [ and ] nudge 1 ms, { and } one sample.
7. Export also writes copies of each recording lined up to the blend's timeline, in `Adjusted AUD/Source N/` and `Adjusted SBD/Source N/`.

## Recordings of different shows

Say you have one show as a dry in-ear feed, and two audience recordings from other nights of the same tour. No lineup can follow that, since the band never played it the same way twice. So it is done song by song instead.

1. On Add audio, set "It is from" to a different show on every recording that is one. Recording 1 is the show you are building.
2. Line up is now "Put the set together". Press "Match the songs". Songs are paired by title, and "Renames" covers working titles and spellings.
2.5. No titles, or one long file? Open "Songs" on that card. "Find names by matching" compares it with the titled recordings, finds each song in it and splits it there.
3. The table has a row per song. Pick who leads it and tick who fills in. Each pair is measured beat by beat. If the band played to a click, a plain shift lines the whole song up. Where they did not, each section is stretched to fit. A section that will not line up is left out, and the row says so.
4. Set the running order: as Recording 1 played them, by place in the show, or your own with Up and Down.
5. Pick where the other nights go, under the lead or around it as its room, and at what level. "Turn its singer down in the centre" helps when two different vocal takes fight each other.
6. "Build the blend" puts it all together, smooths the joins between songs, and Clean up, Tracks and Export work on the result.

"Measure the selected song again" and "Pair by hand" are there for the rows you do not agree with. LISTEN TO EVERY SONG BEFORE YOU SHARE IT. Two singers on two nights phrase differently, and no measurement catches that as well as you do.

## Making a release out of it

On **Tracks**:

- **Even out level and tone** brings songs from different sources to one level and one tone, with limits, so a quiet song stays a quiet song. Mark those Quiet, and mark a talking break Break.
- **Pseudo-stereo for near-mono tracks** adds width that folds back to the same mono.
- With one recording, the page offers to start where the show starts, if there is a long wait before it.

On **Export**:

- **Release EQ** measures the show's long-term spectrum and suggests a smooth curve toward a live album. Pick the target, look at the curve, tick "Use this curve". It is off until you do.
- **Loudness.** "See where it lands" measures the show first. If the limiter would have to work too hard to reach the target, it stops short of it and the report says where it landed. Louder than that just flattens the drums.
- **Lay out as CDs** splits the show over discs at 44.1 kHz and 16 bits, with sector-exact tracks, a folder and a cue sheet per disc. You can move the disc changes, and "Also one file per disc" writes an image to burn.
- **Cover art** goes into every file and next to them. PNG and JPEG both work.
- **Say in each comment which recordings play**, **ReplayGain** and a **chapter list** for a video description are ticks.

The report, the SHA-256 sums and the read-back check cover every file, whatever the layout.

## Templates

A template is everything done to a project, without the audio: which recording is which, the lineup (with any gaps and edits), the song pairs, the repairs, the blend settings, the cleanup chain, track splits and titles, tags and export settings. Say you sent someone MP3s of a show and they built the blend: they can send back a template, and you redo it on your lossless files.

1. Start a project and add the recordings in the same order as the template's (Recording 1 first), with the same files.
2. File > Apply template... and pick the `.json` file. It checks that the recordings have the same number of files at about the same lengths, and refuses if not.
3. It sets everything, lines up again any recording whose files differ in length from the template's by more than 2 ms (an MP3 and its lossless source can differ by a few samples), builds the blend and opens Clean up. Then Export as usual.

File > Export template... writes the open project's template as `<project title>-<unix time>.json` in the folder you pick. Lineup points are stored against each file ("file 3, 41.2 s in"), so files that only differ in length at their ends still line up exactly.

## Stem separation on a GPU

The AI build runs Demucs on the CPU. If you have a GPU and your own Demucs install (with CUDA or ROCm PyTorch), open Preferences > Demucs and choose External. Give it the command (`demucs` by default) and, optionally, a Python environment to activate. AUD_2_SBD then calls your install for the Stem rebalance stage and reads the stems back. The Test button checks the command works before you render. This setting is in the AI build, since the standard build does not show the Stem rebalance stage.

## Project folder

```
~/Music/AUD_2_SBD/<project>/
  project.json         settings, chain, markers, tags
  <your original files, names unchanged>
  Edit.flac            the output (your name, FLAC or WAV)
  Edit/                one file per track, if you split
  Edit.txt             report: per track SHA-256, recordings, loudness and true peak before and after,
                       and in Notes the matrix, lineup, chain, leveling and output settings
  Edit.sha256          SHA-256 of every audio file written (check with sha256sum -c Edit.sha256)
  <album> chapters.txt chapter list, if you ticked it
  Edit/CD1/ ...        a folder and a cue sheet per disc, if you laid it out as CDs (the report and
                       the sums go in Edit/ then too)
  Source 2/ ...        matrix only: originals of the other sources
  Adjusted AUD/ ...    matrix only: lined up copies
  Adjusted SBD/ ...
```

The repair cache lives in `~/.cache/AUD_2_SBD/` and can be deleted any time. It is rebuilt when needed. Preferences sets a size limit (50 GB by default) and lists what each project takes up, with a Clean up button for each. Working files that nothing needs any more are removed as you go.

## Checking a tape pair from the command line

`tools/check_reference_pair.py` measures an audience file against a soundboard of the same show, without the GUI: speed difference, start offset, drift spread, and the band by band level difference. Handy before you start a session, or to check matrix changes against a pair you know.

```
python3 tools/check_reference_pair.py aud.flac sbd.flac
```

## Running from source

1. Install Python 3, ffmpeg, PortAudio, libsndfile, rubberband and flac from your package manager. I use apt, so in my case: `sudo apt install python3-venv ffmpeg libportaudio2 libsndfile1 rubberband-cli flac`. It depends on your system.
2. Install LSP Plugins (VST3) into `~/.vst3/` or `/usr/lib/vst3/`, or set `AUD_2_SBD_LSP_VST3` to the `lsp-plugins.vst3` folder.
3. Create a venv and install the packages: `python3 -m venv .venv && . .venv/bin/activate && pip install -r requirements.txt`.
3.5. For stem separation also run `pip install -r requirements-ai.txt`.
4. Start it: `python3 -m aud_2_sbd.main`.
5. Run the tests: `pip install pytest && QT_QPA_PLATFORM=offscreen python3 -m pytest -q tests`.

## Building the AppImage yourself

`bash build_appimage.sh x86_64 standard` (or `aarch64`, or `ai`). It needs cmake, a C compiler, patchelf, 7z, the ALSA headers, libsndfile, rubberband and metaflac on the build machine, plus pkg-config and the Opus headers for an aarch64 AI build (a Rust toolchain is installed if one is missing). Python packages install from wheels only, except the few listed in `packaging/source_builds.txt`. Run it with the Python that `bash packaging/pick_python.sh <flavor>` prints. Each step is its own script in `packaging/`, and `build_appimage.sh` runs them in order. Everything it pulls (ffmpeg, LSP Plugins, PortAudio, appimagetool, Python packages) is the latest at build time.

## Making a release

1. On GitHub, go to Releases and click "Draft a new release".
2. Create a new tag there, like `v1.1.0`, fill in the notes, and publish it.
3. Go to Actions and click the Build workflow.
4. Click Run workflow. Under "Use workflow from", pick the tag you just made, NOT a branch.
5. Run it. It builds all four AppImages (x86_64 and aarch64, standard and AI) from that tag and attaches them to that release. Running it again on the same tag replaces the files.

If you pick a branch, or a tag with no release yet, the workflow stops right away and says which.

## Limits

- No video playback. Video files are audio sources only.
- Splits in a show nobody has titled are manual. Automatic song-break detection was tried and left out: on a real show it found about half the breaks and as many false ones, since a band that runs songs together leaves no gap to find. Finding songs by matching works, but it needs another recording with titles.
- Different shows only fit where the band played the same arrangement. A song they stretch out every night will mostly be left alone.
- Stem rebalance on CPU is slow: plan on several times the recording's length.
- Line up matches by spectrum shape, which lines up on where the sound's energy lands. On a far camera mic in a big room that can sit a few milliseconds after the direct sound. That is inaudible under a soundboard, but a sync pin by hand can override it.
- A lineup edit placed by "match" (no blank, no file join nearby) can sit up to a few hundred ms from the real cut. Play it to check.
- An edit under a quarter second away from a file join is not split: the lineup follows it smoothly instead, so for a couple of seconds around it the fill can sit a little off. Real tape edits run to seconds.
- In a feedback or noise jam the matches are loose; the lineup bridges it with a smooth curve, which can be tens of ms off under the noise.
- Source 1's file gaps are measured by the first recording after it. If that recording does not play through a join, the join is treated as having nothing missing. When the gap falls inside one long file of that recording, it is looked for up to 25 minutes on.

Now you have an app that takes a rough audience tape, fixes what it can, lines it up with any other recordings of the show, and writes tagged files, a report and checksums, every file read back and checked, ready to share. Tinker with the chain as you see fit.

## More

- [CHANGELOG.md](CHANGELOG.md): what changed in each update
- [maintenance.md](maintenance.md): what to check every couple of months

## License

GPL-3.0. See LICENSE.
