"""The 19 kHz pilot tone of a stereo radio, left in a recording of a singer's in-ear feed.

Stereo in-ear transmitters send a steady tone at 19 kHz beside the music, as FM radio does, and nothing
musical comes through above about 16 kHz. When the tone is there, the app offers a steep low-pass that
takes it out, and asks whether this is an in-ear feed or an FM broadcast.
"""
import numpy as np
from scipy import signal

from aud_2_sbd import constants
from aud_2_sbd.core import chunk_stream


def detect(x, sr, looks=12, seconds=2.0):
    """{'found', 'db'}: how far a line at 19 kHz stands over its surroundings, at the median of a few looks
    through a (memmapped) recording."""
    if sr < 2 * constants.PILOT_HZ + 1500:
        return {"found": False, "db": 0.0}
    n = int(seconds * sr)
    rises = []
    for a in np.linspace(0, max(x.shape[0] - n, 0), looks).astype(int):
        block = np.asarray(x[a:a + n], dtype=np.float64)
        if len(block) < n // 2 or np.abs(block).max() < 1e-5:
            continue
        f, p = signal.welch(block.mean(axis=1), sr, nperseg=min(16384, len(block)))
        near = (f > constants.PILOT_HZ - 60) & (f < constants.PILOT_HZ + 60)
        around = (np.abs(f - constants.PILOT_HZ) > 200) & (np.abs(f - constants.PILOT_HZ) < 900)
        line = p[near].max()
        if line * (f[1] - f[0]) * 1.5 < 1e-10:          # under -100 dBFS: nothing worth filtering
            rises.append(0.0)
            continue
        rises.append(10 * np.log10(line / (np.median(p[around]) + 1e-20)))
    db = float(np.median(rises)) if rises else 0.0
    return {"found": db >= constants.PILOT_MIN_DB, "db": round(db, 1)}


def lowpass(sr):
    return signal.firwin(1023, constants.PILOT_LOWPASS_HZ, fs=sr, window=("kaiser", 9.0)).astype(np.float32)


def remove(x, out_path, sr, progress=None):
    taps = lowpass(sr)
    return chunk_stream.process(x, out_path, sr, lambda b, _: signal.oaconvolve(b, taps[:, None], mode="same", axes=0),
                                margin_s=1024 / sr, progress=progress)
