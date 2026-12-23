"""Match one performance of a song onto another, beat by beat.

1. A rough path through both songs by dynamic time warping on chroma and MFCC.
2. Every beat of the first performance, moved to where the onsets of the second agree best.
3. Beats that disagree with their neighbours are dropped, and the rest are split into sections wherever
   the arrangement differs (an extra bar, a longer break), since the offset jumps there.

What to do with the sections is decided afterwards: many bands play to a click, and then one plain
shift per section is enough (core/click_lock.py); otherwise each section is stretched (stretch below).
Both performances are mono at BEAT_SR here, the second already pitch-corrected.
"""
import subprocess
import tempfile
from pathlib import Path

import numpy as np
import soundfile as sf
from scipy.signal import medfilt

from aud_2_sbd import constants
from aud_2_sbd.core import ffmpeg_runner

SR = constants.BEAT_SR
HOP = constants.BEAT_HOP


def available():
    """rubberband does the stretching; without it only click-locked songs can be used."""
    try:
        return ffmpeg_runner.tool_path(constants.RUBBERBAND_NAME)
    except FileNotFoundError:
        return None


def to_rate(x, sr):
    import soxr
    x = np.asarray(x, dtype=np.float32)
    mono = x.mean(axis=1) if x.ndim == 2 else x
    return soxr.resample(mono, sr, SR, quality="HQ").astype(np.float32)


def onsets(x, hop=HOP):
    import librosa
    return librosa.onset.onset_strength(y=x, sr=SR, hop_length=hop)


def _features(x):
    """Chroma and MFCC averaged over BEAT_DTW_FRAMES frames."""
    import librosa
    chroma = librosa.feature.chroma_cqt(y=x, sr=SR, hop_length=HOP)
    mfcc = librosa.feature.mfcc(y=x, sr=SR, hop_length=HOP, n_mfcc=20)[1:]
    mfcc = (mfcc - mfcc.mean(axis=1, keepdims=True)) / (mfcc.std(axis=1, keepdims=True) + 1e-9)
    d = constants.BEAT_DTW_FRAMES
    n = min(chroma.shape[1], mfcc.shape[1]) // d * d
    stacked = np.vstack([chroma[:, :n], 0.3 * mfcc[:, :n]])
    return stacked.reshape(len(stacked), -1, d).mean(axis=2)


def rough_path(a, b):
    """(times in a, times in b, cost per step) of the warping path."""
    import librosa
    cost, path = librosa.sequence.dtw(X=_features(a), Y=_features(b), metric="cosine")
    t = path[::-1] * constants.BEAT_DTW_FRAMES * HOP / SR
    ta, first = np.unique(t[:, 0], return_index=True)
    return ta, np.maximum.accumulate(t[:, 1])[first], float(cost[-1, -1] / len(path))


def _z(x):
    return (x - x.mean()) / (x.std() + 1e-9)


def local_lag(oa, ob, ia, ib, half, search):
    """(lag in frames with a parabolic peak, correlation) of ob around ib against oa around ia."""
    if ia - half < 0 or ia + half >= len(oa) or ib - half - search < 0 or ib + half + search >= len(ob):
        return None
    x = _z(oa[ia - half:ia + half])
    cs = np.array([np.dot(x, _z(ob[ib + s - half:ib + s + half])) / len(x) for s in range(-search, search + 1)])
    k = int(cs.argmax())
    d = 0.0
    if 0 < k < len(cs) - 1:
        den = cs[k - 1] - 2 * cs[k] + cs[k + 1]
        d = (cs[k - 1] - cs[k + 1]) / (2 * den) if den else 0.0
    return k + d - search, float(cs[k])


def beats(a, b):
    """(rows of (time in a, time in b, correlation) that held up, warping cost)."""
    import librosa
    oa, ob = onsets(a), onsets(b)
    ta, tb, cost = rough_path(a, b)
    _, frames = librosa.beat.beat_track(onset_envelope=oa, sr=SR, hop_length=HOP)
    fr = HOP / SR
    half, search = int(constants.BEAT_WINDOW_S / fr), int(constants.BEAT_SEARCH_S / fr)
    rows = []
    for ia in np.asarray(frames, dtype=int):
        ib = int(round(np.interp(ia * fr, ta, tb) / fr))
        hit = local_lag(oa, ob, ia, ib, half, search)
        if hit:
            rows.append((ia * fr, (ib + hit[0]) * fr, hit[1]))
    r = np.array(rows) if rows else np.zeros((0, 3))
    if len(r) < 5:
        return np.zeros((0, 3)), cost
    off = r[:, 1] - r[:, 0]
    keep = (np.abs(off - medfilt(off, 5)) < constants.BEAT_MAX_OFF_S) & (r[:, 2] >= constants.BEAT_MIN_CORR)
    return r[keep], cost


def sections(rows):
    """Beats grouped where the offset holds; groups that are short or match badly are dropped."""
    if not len(rows):
        return []
    off = rows[:, 1] - rows[:, 0]
    cuts = np.where(np.abs(np.diff(off)) > constants.BEAT_SECTION_JUMP_S)[0] + 1
    return [s for s in np.split(rows, cuts) if len(s) >= constants.BEAT_SECTION_MIN_BEATS
            and np.median(s[:, 2]) >= constants.BEAT_SECTION_MIN_CORR]


def _edges(section, len_a, len_b):
    """((a from, a to), (b from, b to)): the section reaching BEAT_EDGE_S past its first and last beat."""
    a, b = section[:, 0], section[:, 1]
    b = b[0] + np.maximum.accumulate(medfilt(b - b[0], 3)) if len(b) >= 3 else b
    rate = (b[-1] - b[0]) / max(a[-1] - a[0], 1e-6)
    lead = min(constants.BEAT_EDGE_S, a[0], b[0] / max(rate, 1e-6))
    tail = min(constants.BEAT_EDGE_S, len_a - a[-1], (len_b - b[-1]) / max(rate, 1e-6))
    return (a[0] - lead, a[-1] + tail), (b[0] - lead * rate, b[-1] + tail * rate), a, b


def stretch(b_audio, sr, section, len_a):
    """(start in a (s), audio): the section of the second performance laid onto the first's beats.

    rubberband's default engine with a time map. Its finer engine moved the output by about 96 ms when
    given a time map in testing."""
    (a0, a1), (b0, b1), a, b = _edges(section, len_a, len(b_audio) / sr)
    i0, i1 = int(round(b0 * sr)), int(round(b1 * sr))
    want = int(round((a1 - a0) * sr))
    pairs = [(0, 0)]
    for x, y in zip(a, b):
        p = (int((y - b0) * sr), int((x - a0) * sr))
        if p[0] - pairs[-1][0] >= int(0.05 * sr) and p[1] - pairs[-1][1] >= int(0.05 * sr):
            pairs.append(p)
    if len(pairs) > 1 and (i1 - i0 - pairs[-1][0] < int(0.05 * sr) or want - pairs[-1][1] < int(0.05 * sr)):
        pairs.pop()
    pairs.append((i1 - i0, want))
    with tempfile.TemporaryDirectory(prefix="aud2sbd_") as tmp:
        src, out, table = (str(Path(tmp) / n) for n in ("in.wav", "out.wav", "map.txt"))
        sf.write(src, np.asarray(b_audio[i0:i1], dtype=np.float32), sr, subtype="FLOAT")
        Path(table).write_text("".join(f"{x} {y}\n" for x, y in pairs))
        subprocess.run([ffmpeg_runner.tool_path(constants.RUBBERBAND_NAME), "-q", "-M", table, "-D", f"{want / sr:.6f}",
                        src, out], check=True, capture_output=True)
        y, _ = sf.read(out, dtype="float32", always_2d=True)
    if len(y) < want:
        y = np.pad(y, ((0, want - len(y)), (0, 0)))
    return a0, y[:want]


def accuracy(a, placed, weight, rows, sr):
    """(median ms, 90% ms, beats checked): how far apart the onsets of both sit at the mapped beats, on a
    finer scale than the map was made with. a: the first performance, placed: the second, laid onto it."""
    hop = 128
    fr = hop / SR
    oa, ob = onsets(a, hop), onsets(placed, hop)
    lags = []
    for t in rows[:, 0]:
        i = int(t / fr)
        k = int(t * sr)
        if k >= len(weight) or weight[k] < 0.99:
            continue
        hit = local_lag(oa, ob, i, i, int(1.0 / fr), int(0.06 / fr))
        if hit and hit[1] > constants.BEAT_MIN_CORR:
            lags.append(abs(hit[0]) * fr * 1000)
    if not lags:
        return None, None, 0
    return round(float(np.median(lags)), 1), round(float(np.percentile(lags, 90)), 1), len(lags)
