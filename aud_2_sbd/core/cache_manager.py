"""How much disk each project's working files take, and cleaning them up.

A finished blend needs none of the recordings' warped copies, repair renders and measuring files it was
made from; they come back by themselves when something needs them. What stays is the audio that is
played and exported.
"""
import json
import shutil
from pathlib import Path

from aud_2_sbd import constants

# made on the way to a blend, and made again when needed
INTERMEDIATE = ("warp_*.npy", "edited*_*.npy", "decoded_*.npy", "export_*.npy", "*.partial.npy", "*.raw", "pairs/*.json")
KEEP = ("matrix_", "set_", "shaped_", "working_source", "singer")      # singer: hours of separation, never thrown away lightly


def size(folder):
    folder = Path(folder)
    return sum(p.stat().st_size for p in folder.rglob("*") if p.is_file()) if folder.exists() else 0


def projects():
    """[(cache folder, name, bytes)], the largest first."""
    root = Path(constants.CACHE_ROOT)
    if not root.exists():
        return []
    out = [(p, p.name.rsplit("-", 1)[0], size(p)) for p in root.iterdir() if p.is_dir()]
    return sorted(out, key=lambda x: -x[2])


def free_gb(path=None):
    p = Path(path or constants.CACHE_ROOT)
    while not p.exists() and p != p.parent:
        p = p.parent
    return shutil.disk_usage(p).free / 1e9


def is_low():
    return free_gb() < constants.CACHE_LOW_DISK_GB


def tidy(folder, keep=()):
    """Delete a project's intermediates. keep: paths something still plays from. Returns bytes freed."""
    folder = Path(folder)
    if not folder.exists():
        return 0
    held = {Path(k).resolve() for k in keep if k}
    freed = 0
    for pattern in INTERMEDIATE:
        for p in folder.glob(pattern):
            if p.resolve() not in held and p.is_file():
                freed += p.stat().st_size
                p.unlink(missing_ok=True)
    return freed


def tidy_blend(folder, output):
    """After a blend is built: its intermediates, every older blend, and the recordings' repair renders go."""
    folder = Path(folder)
    if not output or not Path(output).exists():
        return 0
    freed = tidy(folder, [output])
    for p in folder.glob("*.npy"):
        old_blend = p.name.startswith(("matrix_", "set_")) and p.resolve() != Path(output).resolve()
        if old_blend or not p.name.startswith(KEEP):
            freed += p.stat().st_size
            p.unlink(missing_ok=True)
    for p in folder.glob("set_*.json"):
        if p.stem != Path(output).stem:
            p.unlink(missing_ok=True)
    return freed


def clean(folder):
    """Everything of one project; opening it again rebuilds what it needs. Returns bytes freed."""
    n = size(folder)
    shutil.rmtree(folder, ignore_errors=True)
    return n


def label(n_bytes):
    return f"{n_bytes / 1e9:.1f} GB" if n_bytes >= 1e9 else f"{n_bytes / 1e6:.0f} MB"


def project_folder_names():
    """Cache folders whose project is gone or moved: nothing will use them again."""
    out = []
    for folder, name, n in projects():
        marker = folder / "project_path.json"
        try:
            home = Path(json.loads(marker.read_text())["path"])
        except (OSError, ValueError, KeyError):
            continue
        if not (home / constants.PROJECT_FILE_NAME).exists():
            out.append((folder, name, n))
    return out


def remember(folder, project_folder):
    """Note in a cache which project it belongs to."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "project_path.json").write_text(json.dumps({"path": str(Path(project_folder).resolve())}))
