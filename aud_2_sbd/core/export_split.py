"""One file per split segment: NN. Title.flac in a folder named after the output.

Returns (path, title, seconds, disc, start frame, end frame) per file."""
from pathlib import Path

from aud_2_sbd.core import export_render, project_store, split_markers, tag_writer


def write(rendered, sr, folder, markers, fmt, depth, tags, out_sr=None, disc_of=None, progress=None):
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    total_s = rendered.shape[0] / sr
    segs = split_markers.segments(markers, total_s)
    ext = ".flac" if fmt == "FLAC" else ".wav"
    written = []
    for k, (t0, t1, number, title) in enumerate(segs):
        name = project_store.safe_name(f"{number:02d}. {title}") + ext
        path = folder / name
        export_render.write_file(rendered, sr, path, fmt, depth, out_sr, int(t0 * sr), int(t1 * sr), seed=number)
        disc = disc_of(t0) if disc_of else 1
        tag_writer.write(path, dict(tags, title=title, tracknumber=number, tracktotal=len(segs),
                                    discnumber=disc, disctotal=tags.get("disctotal", 1)))
        written.append((path, title, t1 - t0, disc, int(t0 * sr), int(t1 * sr)))
        if progress:
            progress((k + 1) / len(segs))
    return written
