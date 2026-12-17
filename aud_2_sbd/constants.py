"""Every path, range, default and name the app uses lives here, and only here."""
from pathlib import Path

APP_NAME = "AUD_2_SBD"
APP_VERSION = "1.2.0"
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
SOURCE_TYPES = ("SBD", "AUD", "Video", "Other")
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
