"""How far one recording's pitch sits from another's, in cents, measured song by song.

One tape can run at two speeds: a side recorded on one deck and a side on another. So the
correction belongs to each file, not to the recording.

Two measurements. Pairwise, for a file whose music another recording also has: both long-term
spectra on a log-frequency scale with 2-cent bins, the slow shape taken out so only the partials
remain, slid against each other. Absolute, for a file nothing matches: the same spectrum folded into
one semitone, whose centre of mass says how far the instruments sit from the A440 grid; the
difference between that and Source 1's own figure is the correction.

A tuning estimate from a single recording is not used for pairs: in testing it was more than 5
cents out on about one song in thirteen, by up to 29 cents, where the pairwise figure was right.
"""
import numpy as np
from scipy import signal
from scipy.ndimage import uniform_filter1d

from aud_2_sbd import constants

RATE = 11025
NPERSEG = 1 << 16
CENTS_PER_BIN = 1200.0 / constants.PITCH_BINS_PER_OCTAVE
DETREND_BINS = 100              # two semitones
MAX_SECONDS = 420.0


def to_rate(x, sr):
    """Mono float32 at RATE, from the middle MAX_SECONDS of a (memmapped) recording."""
    n = min(x.shape[0], int(MAX_SECONDS * sr))
    a = max(0, (x.shape[0] - n) // 2)
    g = np.gcd(int(sr), RATE)
    out = []
    step = int(60 * sr)
    for i in range(a, a + n, step):
        block = np.asarray(x[i:min(i + step, a + n)], dtype=np.float32)
        block = block.mean(axis=1) if block.ndim == 2 else block
        out.append(signal.resample_poly(block, RATE // g, int(sr) // g).astype(np.float32))
    return np.concatenate(out) if out else np.zeros(0, dtype=np.float32)


def partials(mono):
    """Log spectrum of mono audio at RATE, PITCH_BINS_PER_OCTAVE bins per octave, slow shape removed.
    Each 6 s frame counts the same, so one loud chorus does not outvote the song."""
    n = min(NPERSEG, len(mono))
    if n < RATE:
        return None
    win = signal.get_window("hann", n)
    size = NPERSEG * 2
    acc, count = np.zeros(size // 2 + 1), 0
    for i in range(0, max(len(mono) - n, 0) + 1, n // 2):
        frame = mono[i:i + n]
        level = np.sqrt(np.mean(frame ** 2))
        if level < 1e-5:
            continue
        acc += np.abs(np.fft.rfft(frame * win / level, size)) ** 2
        count += 1
    if not count:
        return None
    bins = constants.PITCH_BINS_PER_OCTAVE * constants.PITCH_OCTAVES
    hz = constants.PITCH_FMIN_HZ * 2 ** (np.arange(bins) / constants.PITCH_BINS_PER_OCTAVE)
    f = np.fft.rfftfreq(size, 1 / RATE)
    m = np.log(np.interp(hz, f, np.sqrt(acc / count)) + 1e-9)
    return m - uniform_filter1d(m, DETREND_BINS)


def pairwise(a, b):
    """(cents b sits above a, correlation at that shift) from two partials() spectra."""
    if a is None or b is None:
        return 0.0, 0.0
    reach = int(constants.PITCH_SEARCH_CENTS / CENTS_PER_BIN)
    core = a[reach:-reach]
    core = (core - core.mean()) / (core.std() + 1e-12)
    cs = np.empty(2 * reach + 1)
    for k in range(len(cs)):
        w = b[k:k + len(core)]
        cs[k] = np.dot(core, w - w.mean()) / (len(core) * (w.std() + 1e-12))
    k = int(np.argmax(cs))
    d = 0.0
    if 0 < k < len(cs) - 1:
        den = cs[k - 1] - 2 * cs[k] + cs[k + 1]
        d = 0.5 * (cs[k - 1] - cs[k + 1]) / den if den != 0 else 0.0
    return float((k + d - reach) * CENTS_PER_BIN), float(cs[k])


def grid_offset(p):
    """(cents above the A440 grid in -50..50, how clearly 0..1) from one partials() spectrum."""
    if p is None:
        return 0.0, 0.0
    per = int(round(100 / CENTS_PER_BIN))
    # PITCH_FMIN_HZ is an A, so bin 0 sits on the grid
    fold = np.maximum(p[:len(p) // per * per], 0).reshape(-1, per).sum(axis=0)
    z = (fold * np.exp(2j * np.pi * np.arange(per) / per)).sum() / (fold.sum() + 1e-12)
    return float(np.angle(z) / (2 * np.pi) * 100), float(np.abs(z))


def check_against_neighbours(cents, corrs):
    """'ok' or 'check' per file: a file more than PITCH_CHECK_CENTS off both its neighbours with a weak
    match is more likely measured wrong than running at its own speed."""
    out = []
    for i, (c, q) in enumerate(zip(cents, corrs)):
        near = [cents[j] for j in (i - 1, i + 1) if 0 <= j < len(cents)]
        odd = bool(near) and all(abs(c - o) > constants.PITCH_CHECK_CENTS for o in near)
        out.append("check" if odd and q < constants.PITCH_MIN_CORR else "ok")
    return out


def settle(cents, corrs, medium):
    """One value per song to use, and a flag per song. A digital recording gets one offset for the
    whole show (its clock does not wander), 0 when that is under PITCH_IGNORE_CENTS. A tape keeps one
    per song, except a song far from the show's median, which gets the median."""
    cents, corrs = np.asarray(cents, dtype=float), np.asarray(corrs, dtype=float)
    good = corrs >= constants.PITCH_MIN_CORR
    mid = float(np.median(cents[good] if good.any() else cents)) if len(cents) else 0.0
    if medium not in constants.WANDERING_MEDIA:
        one = 0.0 if abs(mid) < constants.PITCH_IGNORE_CENTS else mid
        return [one] * len(cents), ["show"] * len(cents)
    use, flags = [], []
    for c in cents:
        far = abs(c - mid) > constants.PITCH_TAPE_LIMIT_CENTS
        use.append(mid if far else float(c))
        flags.append("median" if far else "ok")
    return use, flags


def measure_files(files, partners, own_grid=None):
    """Offsets for a list of recordings of songs. files: (audio, sr) per file. partners: (audio, sr) of
    the same music in Source 1, or None. own_grid: Source 1's median grid_offset, for files without a
    partner. Returns [{'cents', 'confidence', 'method', 'flag'}]; positive means the file runs fast."""
    rows = []
    for (x, sr), partner in zip(files, partners):
        p = partials(to_rate(x, sr))
        if partner is not None:
            c, q = pairwise(partials(to_rate(*partner)), p)
            rows.append({"cents": c, "confidence": q, "method": "pair"})
        else:
            c, q = grid_offset(p)
            rows.append({"cents": c - (own_grid or 0.0), "confidence": q, "method": "tuning"})
    flags = check_against_neighbours([r["cents"] for r in rows], [r["confidence"] for r in rows])
    for r, flag in zip(rows, flags):
        r.update(flag=flag, cents=round(r["cents"], 1), confidence=round(r["confidence"], 2))
    return rows
