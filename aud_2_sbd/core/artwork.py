"""Cover art for a release: a cover small enough to embed, folder.jpg beside the files, and every
picture or booklet as it came in the Artwork folder. ffmpeg does the scaling."""
import shutil
from pathlib import Path

from aud_2_sbd import constants
from aud_2_sbd.core import ffmpeg_runner

IMAGES = (".jpg", ".jpeg", ".png", ".webp", ".tif", ".tiff", ".bmp")


def files(art):
    """Every chosen file that exists: front, back, disc labels, extras. art: project["artwork"]."""
    art = art or {}
    listed = [art.get("front"), art.get("back")] + list(art.get("labels") or []) + list(art.get("extra") or [])
    return [Path(p) for p in listed if p and Path(p).is_file()]


def missing(art):
    art = art or {}
    listed = [art.get("front"), art.get("back")] + list(art.get("labels") or []) + list(art.get("extra") or [])
    return [str(p) for p in listed if p and not Path(p).is_file()]


def cover_jpeg(front, out_path, px=constants.COVER_EMBED_PX):
    """The front as a JPEG no larger than px on its longer side."""
    ffmpeg_runner.run(["-i", str(front), "-frames:v", "1", "-vf",
                       f"scale='min({px},iw)':'min({px},ih)':force_original_aspect_ratio=decrease:flags=lanczos,"
                       f"format=yuvj444p", "-q:v", "2", str(out_path)])
    return out_path


def place(art, release_folder, disc_folders=()):
    """Copy the artwork into a release. Returns (cover JPEG to embed or None, files written)."""
    release_folder = Path(release_folder)
    chosen = files(art)
    if not chosen:
        return None, []
    folder = release_folder / constants.ARTWORK_DIR
    folder.mkdir(parents=True, exist_ok=True)
    written, taken = [], set()
    for p in chosen:
        name, n = p.name, 2
        while name.lower() in taken:
            name, n = f"{p.stem} {n}{p.suffix}", n + 1
        taken.add(name.lower())
        shutil.copy2(p, folder / name)
        written.append(folder / name)
    front = (art or {}).get("front")
    if not front or not Path(front).is_file():
        return None, written
    cover = cover_jpeg(front, release_folder / "folder.jpg")
    written.append(cover)
    for d in disc_folders:
        shutil.copy2(cover, Path(d) / "folder.jpg")
        written.append(Path(d) / "folder.jpg")
    return cover, written
