"""ReplayGain with metaflac, over every file of a release in one run, so album gain covers all its
discs. It rewrites the files' tags, so hashing and the read-back check come after it."""
import subprocess

from aud_2_sbd import constants
from aud_2_sbd.core import ffmpeg_runner


def available():
    try:
        return ffmpeg_runner.tool_path(constants.METAFLAC_NAME)
    except FileNotFoundError:
        return None


def add(paths):
    """'' when it worked, else a line for the report saying why there is none."""
    tool = available()
    paths = [str(p) for p in paths if str(p).lower().endswith(".flac")]
    if not paths:
        return "ReplayGain: skipped, it needs FLAC files"
    if tool is None:
        return "ReplayGain: skipped, metaflac was not found"
    result = subprocess.run([tool, "--add-replay-gain", *paths], capture_output=True, text=True, check=False)
    if result.returncode:
        return "ReplayGain: skipped, metaflac said: " + (result.stderr.strip().splitlines() or ["no reason"])[-1][-160:]
    return ""
