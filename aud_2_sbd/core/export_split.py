"""One file per track, cut from the finished master.

Without discs: "NN. Title.flac" in one folder. As CDs: a folder per disc, "NN - Title.flac" numbered
from 1 on each, cut on CD frames, and a cue sheet per disc (plus one file per disc for people who burn
from images, if asked). Returns a record per file written, and the audio it was cut from, so every
file can be read back against it.
"""
from pathlib import Path

from aud_2_sbd import constants
from aud_2_sbd.core import cue_sheet, disc_layout, export_render, safe_filename, tag_writer


def _record(path, audio, start, end, sr, **more):
    return dict({"path": path, "audio": audio, "start": start, "end": end, "seconds": (end - start) / sr}, **more)


def write_plain(master, sr, folder, tracks, fmt, depth, tags_of, cover=None, progress=None):
    """tracks: jobs/shape_job.tracks rows. tags_of(track, number, total, disc) gives a tags dict."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    ext = ".flac" if fmt == "FLAC" else ".wav"
    out = []
    for k, t in enumerate(tracks):
        path = folder / (safe_filename.clean(f"{t['number']:02d}. {t['title']}") + ext)
        a, b = int(t["start"] * sr), min(int(t["end"] * sr), master.shape[0])
        export_render.write_file(master, sr, path, fmt, depth, a, b, seed=t["number"])
        disc = t.get("disc", 1)
        tag_writer.write(path, tags_of(t, t["number"], len(tracks), disc), cover)
        out.append(_record(path, master, a, b, sr, title=t["title"], disc=disc, track=k))
        if progress:
            progress((k + 1) / len(tracks))
    return out


def write_discs(master, sr, folder, tracks, breaks, tags, tags_of, depth, fades=True, images=False, cover=None,
                progress=None):
    """CD folders and cue sheets. Returns (records of the audio files, other files written, disc plan)."""
    folder = Path(folder)
    discs = disc_layout.cut(tracks, breaks, sr, master.shape[0], fades)
    album = safe_filename.clean(tags.get("album") or folder.name)
    records, others = [], []
    for d, disc in enumerate(discs, start=1):
        cd = folder / f"CD{d}"
        cd.mkdir(parents=True, exist_ok=True)
        audio = disc_layout.DiscAudio(master, disc["start"], disc["end"], disc["fade_in"], disc["fade_out"])
        first, last = disc["tracks"]
        names = []
        for n, k in enumerate(range(first, last), start=1):
            t = tracks[k]
            path = cd / (safe_filename.clean(f"{n:02d} - {t['title']}") + ".flac")
            a, b = disc["cuts"][n - 1], disc["cuts"][n]
            export_render.write_file(audio, sr, path, "FLAC", depth, a, b, seed=100 * d + n)
            tag_writer.write(path, tags_of(t, n, last - first, d), cover)
            records.append(_record(path, audio, a, b, sr, title=t["title"], disc=d, track=k))
            names.append((path.name, t["title"], a))
            if progress:
                progress((k + 1) / len(tracks))
        disc_tags = dict(tags, discnumber=d, disctotal=len(discs))
        cue = folder / f"{album} CD{d}.cue"
        cue.write_text(cue_sheet.per_track(disc_tags, [(f"CD{d}/{name}", title) for name, title, _ in names]))
        others.append(cue)
        if images:
            image = folder / "Disc images" / f"{album} CD{d}.flac"
            image.parent.mkdir(exist_ok=True)
            export_render.write_file(audio, sr, image, "FLAC", depth, seed=100 * d)
            tag_writer.write(image, dict(tags_of(tracks[first], 1, 1, d), title=f"{tags.get('album') or folder.name} CD{d}"), cover)
            records.append(_record(image, audio, 0, len(audio), sr, title=f"CD{d} image", disc=None, track=None))
            cue = image.with_suffix(".cue")
            cue.write_text(cue_sheet.image(disc_tags, image.name, [(title, a) for _, title, a in names], constants.CD_RATE))
            others.append(cue)
    return records, others, discs
