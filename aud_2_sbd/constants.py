"""Every path, range, default and name the app uses lives here, and only here."""
from pathlib import Path

APP_NAME = "AUD_2_SBD"
APP_VERSION = "1.3.0"
REPO_URL = "https://github.com/NullAngst/AUD_2_SBD"

# Where things live on disk
PROJECTS_ROOT = Path.home() / "Music" / "AUD_2_SBD"
CACHE_ROOT = Path.home() / ".cache" / "AUD_2_SBD"
CONFIG_ROOT = Path.home() / ".config" / "AUD_2_SBD"
PRESETS_DIR = CONFIG_ROOT / "presets"
SETTINGS_FILE = CONFIG_ROOT / "settings.json"
PROJECT_FILE_NAME = "project.json"
DEFAULT_OUTPUT_NAME = "Edit"
ADJUSTED_AUD_DIR = "Adjusted AUD"
ADJUSTED_SBD_DIR = "Adjusted SBD"

# Bundled tools, relative to the app's own folder (set by the AppImage's AppRun)
BUNDLE_ENV_VAR = "AUD_2_SBD_BUNDLE"
BUNDLED_LIB_DIR = "lib"                 # PortAudio and libsndfile inside the bundle
FFMPEG_NAME = "ffmpeg"
FFPROBE_NAME = "ffprobe"
METAFLAC_NAME = "metaflac"
RUBBERBAND_NAME = "rubberband"
LSP_VST3_RELATIVE = "lsp/lsp-plugins.vst3"
LSP_VST3_ENV_VAR = "AUD_2_SBD_LSP_VST3"
DEMUCS_MODELS_RELATIVE = "demucs_models"
DEMUCS_MODELS = ("htdemucs", "htdemucs_ft")
DEMUCS_STEMS = ("vocals", "drums", "bass", "other")

# LSP plugin names as the VST3 bundle lists them
LSP_PARAMETRIC_EQ = "Parametric Equalizer x16 Stereo"
LSP_MULTIBAND_COMPRESSOR = "Multiband Compressor Stereo x8"
LSP_COMPRESSOR = "Compressor Stereo"
LSP_DEESSER = "Deesser Stereo"
LSP_GRAPHIC_EQ = "Graphic Equalizer x32 Stereo"
LSP_EXPANDER = "Expander Stereo"
LSP_LIMITER = "Limiter Stereo"
# Set on every load. LSP's multiband compressor ships with its detector tilted ("Pink BT"),
# which made it hear 4 kHz about 21 dB and 100 Hz about 9 dB louder than they are, so every
# threshold acted far below where it was set.
LSP_LOAD_DEFAULTS = {LSP_MULTIBAND_COMPRESSOR: {"envelope_boost": "None"}}

# Audio formats
SOURCE_TYPES = ("SBD", "AUD", "Video", "Other")      # what the lineup and blend rules know about
SOURCE_LABELS = ("AUD (audience recording)", "SBD (soundboard)", "PRO (professional recording)", "FM (radio broadcast)",
                 "IEM (in-ear feed)", "AUD-board (open mics mixed at a desk)", "Video", "Matrix")
# suggestions for the free-text type; anything typed is fine, and the report prints it as typed
SOURCE_PRESETS = ("Cassette", "DAT", "Handheld recorder", "Phone or video")
EXPORT_FORMATS = ("FLAC", "WAV")
FLAC_DEPTHS = (16, 24)
WAV_DEPTHS = (16, 24, 32)
MAX_SAMPLE_RATE = 192000

# Processing
CHUNK_SECONDS = 30.0            # repair renders work on chunks this long
CHUNK_MARGIN_SECONDS = 2.0      # overlap on each side so filters settle
PREVIEW_SECONDS = 30.0          # loop-region-first preview length around the playhead
PLAYBACK_BLOCK = 2048
PLAYBACK_AHEAD_S = 0.35         # audio rendered ahead of the speakers; a knob change is heard this late
PLAYBACK_LATENCY = "high"       # PortAudio latency hint: fewer dropouts on busy machines
PLAYBACK_STALL_S = 1.5          # no audio callback for this long while playing: restart the stream
PLAYBACK_LOG = CACHE_ROOT / "playback.log"
AB_MATCH_SECONDS = 10.0         # A/B level match measures this much of what was just heard
LOUDNESS_TARGET_LUFS = -14.0
LOUDNESS_RANGE_LUFS = (-23.0, -9.0)
TRUE_PEAK_CEILING_DB = -1.0
TRUE_PEAK_RANGE_DB = (-3.0, -0.1)

# Analysis
ANALYSIS_NPERSEG = 16384
CLIP_RUN_MIN_SAMPLES = 3
DROPOUT_MIN_MS = 1.0
DROPOUT_FILL_MAX_MS = 20.0

# Matrix placement and tracking (numbers come from the test sets in the build spec)
ENVELOPE_HOP_S = 0.01
ENVELOPE_NFFT = 2048
ENVELOPE_BAND_HZ = (80.0, 5000.0)
ENVELOPE_CLIP_STD = (-2.0, 4.0)        # one loud transient must not outvote a whole song
SPEED_SEARCH_PCT = 3.0
SPEED_COARSE_STEP_PCT = 0.05
SPEED_FINE_STEP_PCT = 0.01
REFINE_WINDOW_S = 20.0
REFINE_STEP_S = 10.0
REFINE_SEARCH_S = 0.6
REFINE_MIN_CONFIDENCE = 0.15
TRACK_WINDOW_S = 1.0
TRACK_HOP_S = 0.5
TRACK_SEARCH_MS = 40.0
TRACK_BAND_HZ = (200.0, 4000.0)
TRACK_MIN_CONFIDENCE = 0.3
TRACK_JUMP_MS = 30.0
JOIN_GAP_S = 0.25                      # consecutive files closer than this are one recording
MAX_PIN_DEVIATION = 0.05        # sync pins implying more than 5% speed change mark a cut, not drift
TRACK_END_MERGE_S = 5.0         # song-end marks from different sources closer than this are one song end
PHAT_BAND_HZ = (200.0, 6000.0)  # GCC-PHAT delay estimates use this band
PHAT_MIN_PEAK_RATIO = 3.0       # a window locks on when its peak stands this far above the rest
PIN_MATCH_SPANS_S = (6.0, 12.0, 20.0)   # music around a pin compared in 1 s windows; wider if it will not lock
PIN_MATCH_SEARCH_S = 0.03       # how far from the click track 2's pin may move
PIN_MATCH_MIN_WINDOWS = 3       # fewer windows locking on than this leaves the click where it is
PIN_MATCH_MIN_FRACTION = 0.2    # ...and at least this share of the windows in the span
PIN_MATCH_MAX_SPREAD_S = 0.002  # the locked windows must agree this closely (median deviation)
PIN_MATCH_SPEED_RANGE = (0.97, 1.03)   # first pin: speeds tried, track 1 s per track 2 s
PIN_MATCH_SPEED_STEP = 0.0025
PYRAMID_BASE = 128              # waveform cache: finest level groups this many samples per bin
PYRAMID_FACTOR = 8              # each coarser level groups this many bins of the one below
PYRAMID_TOP_BINS = 4000         # stop adding levels once one is this small
WARP_SEGMENT_S = 8.0
WARP_MARGIN_S = 0.05
STEADY_TYPE_ORDER = ("Video", "DAT", "Other", "SBD", "AUD")

# Matrix blend defaults (from the demo matrix in the build spec, still provisional)
LAYER_LEVEL_DB = -10.0
LAYER_LEVEL_RANGE_DB = (-18.0, -6.0)
LAYER_HIGHPASS_HZ = 120.0
LAYER_DELAY_MS = 5.0
LAYER_DELAY_RANGE_MS = (-20.0, 20.0)
LAYER_WIDTH = 1.4               # side gain on a layer: it fills the stage around the lead
LAYER_RISE_DB = 7.0             # how far a layer comes up where the lead has gone quiet
LAYER_RISE_QUIET_DB = (-28.0, -12.0)   # lead level under its usual level: full rise at the first, none at the second
LAYER_RISE_ATTACK_S = 0.3
LAYER_RISE_RELEASE_S = 0.06
LAYER_RISE_HOP_S = 0.01
GAP_FILL_FADE_S = 1.5
MATCH_AMOUNT = 0.8
MATCH_MAX_BOOST_LOW_DB = 10.0
MATCH_MAX_BOOST_HIGH_DB = 6.0
MATCH_MAX_CUT_DB = 8.0

# Speed
SPEED_CENTS_RANGE = (-300.0, 300.0)

# Themes
THEMES = ("Light", "Dark")

# Problem bands: band levels measured from the recording, thresholds set relative to them
BAND_LEVEL_WINDOW_S = 0.05      # short-term RMS, close to the compressor's own detector
BAND_LEVEL_CHUNK_S = 8.0        # long recordings are sampled in chunks this long
BAND_LEVEL_CHUNKS = 48
BAND_LEVEL_FLOOR_DB = 45.0      # windows this far under the loudest are silence or fades
SUGGEST_MAX_BAND_OFFSET_DB = 3.0   # analysis never suggests a static band cut or boost past this

# Spectral matching (core/spectral_match.py): for pairs whose waveforms never agree in phase
SPECTRAL_SR = 8000
SPECTRAL_HOP = 40               # 5 ms frames
SPECTRAL_NPERSEG = 512
SPECTRAL_BAND_HZ = (250.0, 3500.0)
SPECTRAL_LEVEL_FRAMES = 401     # 2 s: the slow level taken out of each band
SPECTRAL_MIN_QUALITY = 1.8      # peak over the best other peak; under this a window does not count
WARP_PIECE_S = 120.0            # longest stretch of source resampled in one piece (memory)
GAP_SCAN_WINDOW_S = 6.0         # Source 1 file gaps: windows of the follower matched near each join
GAP_SCAN_HOP_S = 2.0
GAP_SCAN_SEARCH_S = 4.0         # around a confident placement
GAP_SCAN_WIDE_S = 150.0         # around a doubtful one (a file that holds audio Source 1 never had)
GAP_SCAN_LOOK_S = 25.0          # how much of Source 1 either side of a join the fits use
GAP_SCAN_MIN_QUALITY = 1.5
GAP_SCAN_MIN_S = 0.5            # smaller than this is a join with nothing missing
PLACE_SURE_SCORE = 0.15         # a file placement this clear (and PLACE_SURE_RATIO over its runner-up) is trusted
PLACE_SURE_RATIO = 2.5
TRACK_SPECTRAL_BELOW = 0.5      # drift tracking switches to spectral matching when GCC-PHAT locks less than this
TRACK_SPECTRAL_WINDOW_S = 6.0
TRACK_SPECTRAL_HOP_S = 1.0
TRACK_SPECTRAL_SEARCH_S = 0.3
EDIT_MIN_STEP_S = 0.25          # an offset step this big that holds is an edit. Real tape edits run to
                                # seconds; smaller steps away from a file join were wobble or loose
                                # matches in noise, which the smoothing follows instead
JOIN_STEP_S = 0.015             # next to a file join, a step this big is audio lost at the join
EDIT_CONFIRM_POINTS = 3         # windows after a step that must agree before it counts
JOIN_GAP_MAX_S = 0.5            # a step this small, right at a Source 1 file join, is time lost at the join
EDIT_BLANK_DB = -50.0           # a stretch of Source 1 this quiet near an edit is where the edit is


# Files Add audio picks up from a dropped folder
MEDIA_EXTENSIONS = (".flac", ".wav", ".mp3", ".m4a", ".aac", ".ogg", ".opus", ".wv", ".ape", ".aif", ".aiff",
                    ".shn", ".mka", ".mkv", ".mp4", ".mov", ".avi", ".vob", ".mpg", ".mpeg", ".ts", ".m2ts", ".webm")


# ------------------------------------------------------------------ 1.3.0

# Working through long recordings (core/chunk_stream.py) and jobs
STREAM_CHUNK_S = 30.0
HEAVY_POLL_S = 0.2              # how often a waiting job looks whether it may start or was cancelled

# Source 1 gap scan: neighbours, early stop, two joins at a time
GAP_SCAN_FIRST_WINDOWS = 4      # windows per side tried first; if both fits hold, the join is done
GAP_SCAN_WORKERS = 2
GAP_SCAN_FAR_S = 1500.0         # a gap inside one long follower file: how far on its other side is looked for
GAP_SCAN_FAR_PIECE_S = 240.0

# Pitch per file (core/pitch_offset.py)
PITCH_BINS_PER_OCTAVE = 600     # 2-cent steps
PITCH_FMIN_HZ = 110.0
PITCH_OCTAVES = 5
PITCH_SEARCH_CENTS = 300.0
PITCH_MIN_CORR = 0.4
PITCH_CHECK_CENTS = 10.0        # this far off both neighbours with a weak match: flagged, not applied
PITCH_TAPE_LIMIT_CENTS = 12.0   # a tape song further than this from its show's median uses the median
PITCH_IGNORE_CENTS = 3.0        # a digital recording under this is left alone
TAPE_MEDIA = ("Cassette", "DAT", "Reel")
WANDERING_MEDIA = ("Cassette", "Reel")   # DAT is a tape, but its clock does not wander

# Music or crowd (core/stretch_class.py)
MUSIC_WITHIN_DB = 12.0          # Source 1 this close to its own music level...
MUSIC_MIN_PEAKINESS = 2.0       # ...with partials standing out of its spectrum: dB of spread around a
                                # smooth curve. In testing 99.5% of music passed; plain noise reads about 1

# Per-track shaping: tone match, width, level (core/tone_match.py, pseudo_stereo.py, set_level.py)
SHAPE_FIR_TAPS = 8191
SINGLE_COVERAGE = 0.05          # under this much of any other recording, a track counts as single-recording
TONE_CENTRE_HZ = (200.0, 4000.0)
TONE_RANGE_HZ = (25.0, 16000.0)
TONE_LEAD = (0.5, 3.0)          # amount and cap (dB) for Source 1's own songs
TONE_OTHER = (0.7, 4.0)         # for a song only a later recording has
TONE_WIDTH_LEAD = 1.15
TONE_WIDTH_OTHER = 1.25
TONE_WIDTH_HZ = 250.0
TONE_JOIN_FADE_S = 3.0
TONE_DULL_HZ = 8000.0
PSEUDO_MONO_WIDTH = 0.08        # side over mid under this is near-mono
PSEUDO_DELAY_MS = 11.0
PSEUDO_HIGHPASS_HZ = 300.0
PSEUDO_LEVEL = 0.14             # -17 dB
SET_TONE = (0.5, 3.0)
SET_TONE_RANGE_HZ = (60.0, 14000.0)
SET_EDGE_S = 2.0
SET_SUGGEST_SPREAD_LU = 6.0     # songs of one recording spread wider than this: offer to even them out
SET_QUIET_DB = -3.5             # quiet pieces sit this far under the songs (3 to 4 LU sounds right)

# Release EQ (core/stage_release_eq.py): dB per octave below and above 1 kHz, flat under a corner
RELEASE_EQ_TARGETS = {"Live rock": (1.5, 4.5, 100.0), "Gentle": (1.0, 3.5, 100.0), "Bright": (0.0, 3.0, 20.0)}
RELEASE_EQ_PIVOT_HZ = 1000.0
RELEASE_EQ_WINDOW_S = 2.0
RELEASE_EQ_EVERY_S = 20.0
RELEASE_EQ_POINTS_HZ = (31.5, 40, 50, 63, 80, 100, 125, 160, 200, 250, 315, 400, 500, 630, 800, 1000, 1250, 1600, 2000,
                        2500, 3150, 4000, 5000, 6300, 8000, 10000, 12500, 16000)

# Clip repair (core/clip_repair.py)
CLIP_WARN_SAMPLES = 100
CLIP_CONTEXT = 12               # good samples each side the spline runs through
CLIP_MAX_OVER_DB = 6.0

# Built-in limiter (core/peak_limiter.py) and the loudness brake (core/limiter_guard.py)
LIMITER_LOOKAHEAD_MS = 5.0
LIMITER_RELEASE_MS = 80.0
LIMITER_MARGIN_DB = 0.05        # kept under the ceiling, for peaks between the oversampled points
GUARD_TOUCHED = 0.05            # a track passes when the limiter touches this share of it or less...
GUARD_DEEP = 0.01               # ...and this share or less by more than GUARD_DEEP_DB
GUARD_DEEP_DB = 3.0
GUARD_STEP_DB = 0.5
GUARD_MAX_STEPS = 40

# CD layout (core/disc_layout.py)
CD_RATE = 44100
CD_FRAME = 588                  # samples in 1/75 s
CD_LIMITS_S = {"80 minutes (79:57)": 4797.0, "74 minutes": 4440.0}
DISC_FADE_IN_S = 0.5
DISC_FADE_OUT_S = 2.0

# Artwork and tags
COVER_EMBED_PX = 1000
ARTWORK_DIR = "Artwork"

# Pre-show trim (core/preshow_trim.py)
PRESHOW_WINDOW_S = 15.0
PRESHOW_RISE_DB = 8.0
PRESHOW_FADE_S = 4.0
PRESHOW_LOOK_S = 1800.0

# In-ear feeds: the 19 kHz pilot tone of a stereo radio (core/pilot_tone.py)
PILOT_HZ = 19000.0
PILOT_MIN_DB = 20.0
PILOT_LOWPASS_HZ = 16200.0

# Joins between split lossy files (core/join_files.py)
LOSSY_CODECS = ("mp3", "aac", "vorbis", "opus", "wmav1", "wmav2", "ac3", "eac3", "mp2", "atrac3", "atrac3p")
JOIN_HEAL_RATIO = 1.6           # a step this many times the largest normal one nearby
JOIN_HEAL_MS = 1.0              # bent over this much on each side

# Disk cache (core/cache_manager.py)
CACHE_LOW_DISK_GB = 10.0

# Recording cards (core/recording_card.py)
CARD_EXCERPT_S = 60.0
CARD_BANDS_HZ = ((30, 120), (120, 500), (500, 2000), (2000, 6000), (6000, 12000), (12000, 20000))
CARD_WEIGHTS = {"clean": 1.0, "quiet": 0.9, "thin": 0.85, "squashed": 0.85, "boomy": 0.75, "muffled": 0.65,
                "clipped": 0.55}
CARD_QUIET_LUFS = -26.0
CARD_THIN_WIDTH = 0.08
CARD_SQUASHED_LRA = 3.0
CARD_BAND_OFF_DB = 6.0
DRY_LEAD_CORRELATION = 0.9      # a lead this close to mono gets the room layer offered

# Repairs (core/track_edit.py)
EDIT_FADE_S = 4.0
EDIT_QUIET_WINDOW_S = 2.0

# Different shows (core/beat_map.py, click_lock.py, song_locator.py, set_builder.py)
BEAT_SR = 22050
BEAT_HOP = 512
BEAT_DTW_FRAMES = 4
BEAT_WINDOW_S = 1.2
BEAT_SEARCH_S = 0.25
BEAT_MAX_OFF_S = 0.04           # beats further than this from their 5-beat median are dropped
BEAT_MIN_CORR = 0.3
BEAT_SECTION_JUMP_S = 0.1
BEAT_SECTION_MIN_BEATS = 6
BEAT_SECTION_MIN_CORR = 0.4
BEAT_EDGE_S = 0.5               # a section reaches this far past its first and last beat
BEAT_FADE_S = 0.04
CLICK_HOP = 64                  # fine onset hop for the fixed-shift test
CLICK_WINDOW_S = 4.0
CLICK_EVERY_S = 2.5
CLICK_SEARCH_S = 0.08
CLICK_FIND_S = 0.3              # the whole stretch is slid this far first, in case the beats settled off by a bit
BEAT_PART_MAX_MS = 10.0         # a stretched section whose own beats sit further apart than this is left out
CLICK_JOIN_S = 0.06             # sections whose offsets agree this closely are one stretch
CLICK_MIN_STRETCH_S = 12.0
CLICK_MAX_SCATTER_S = 0.008     # onsets this close to a straight line, at the median...
CLICK_MAX_END_S = 0.010         # ...that itself leaves the plain shift by no more than this at either end
CLICK_MOSTLY = 0.8              # share of the matched music in flat stretches to call the pair click-locked
LAYER_MIN_COVERAGE = 0.35
LAYER_LISTEN_COVERAGE = 0.5     # from the line above up to here: flagged for a listen
LAYER_MAX_P90_MS = 18.0
SET_LAYER_LEVELS_DB = (-9.0, -13.0, -17.0)
SET_LAYER_HIGHPASS_HZ = 150.0
SET_LAYER_WIDTH = 1.3
SET_CROSSFADE_S = 4.0
SET_WORKERS = 2
LOCATE_HOP = 8192
LOCATE_FMIN = "C3"
LOCATE_OCTAVES = 6
LOCATE_BINS = 36
LOCATE_BACK_S = 40.0
LOCATE_AHEAD_S = 150.0
LOCATE_LENGTH_FACTOR = 1.25
LOCATE_MAX_COST = 0.10          # over this a song is left unnamed
LOCATE_PAD_S = 12.0

# Room layer around a dry lead (core/room_layer.py)
ROOM_LEVEL_DB = -7.0
ROOM_HIGHPASS_HZ = 140.0
ROOM_DELAY_MS = 10.0
ROOM_MID = 0.72
ROOM_SIDE = 2.4
ROOM_COPIES = ((13.7, 0.50), (23.1, -0.36))   # ms and level of the centre's copies sent to the sides only
ROOM_COPY_HIGHPASS_HZ = 230.0
ROOM_LEAD_SIDE = 0.45           # added to the lead's own sides above ROOM_LEAD_SIDE_HZ
ROOM_LEAD_SIDE_HZ = 250.0
ROOM_SONG_RANGE_DB = 1.2
ROOM_VOCAL_DB = -16.0
ROOM_SWELL_DB = 3.0
ROOM_SWELL_S = 1.5
ROOM_DUCK_DB = 8.0
ROOM_HALL = {"seconds": 1.05, "predelay_ms": 24.0, "level_db": -17.0, "band_hz": (260.0, 5200.0)}
ROOM_HOLE_S = 10.0              # uncovered stretches longer than this inside a song are listed
