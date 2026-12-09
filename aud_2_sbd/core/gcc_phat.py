"""Time delay between two recordings of the same music by GCC-PHAT.

Plain cross-correlation of an audience tape against a soundboard locks onto the loudest tones,
and a sustained note puts a peak every period, so one-second windows land on neighbouring peaks
and scatter: on a test pair, plus or minus 7 ms in two clusters 12 ms apart, with the median
biased by about 2.5 ms. The phase transform divides the cross spectrum by its own magnitude, so
every frequency counts equally and only timing is left. On the same pair every window locked on
and they agreed within 0.1 to 0.3 ms while the band played.
"""
import numpy as np

from aud_2_sbd import constants


def delay(ref, mov, sr, search):
    """Lag (samples, sub-sample) at which mov best lines up inside ref, and whether it locked on.

    ref is mov's length plus search samples on each side; a lag of 0 means mov matches
    ref[search:search + len(mov)]. Positive: mov sits later in ref."""
    n = 1 << int(np.ceil(np.log2(len(ref) + len(mov))))
    a = np.fft.rfft(ref * np.hanning(len(ref)), n)
    b = np.fft.rfft(mov * np.hanning(len(mov)), n)
    freqs = np.fft.rfftfreq(n, 1 / sr)
    lo, hi = constants.PHAT_BAND_HZ
    band = (freqs > lo) & (freqs < hi)
    x = a * np.conj(b)
    x = np.where(band, x / (np.abs(x) + 1e-12), 0)
    cc = np.fft.irfft(x, n)[:2 * search + 1]
    j = int(np.argmax(cc))
    locked = cc[j] > constants.PHAT_MIN_PEAK_RATIO * float(np.median(np.abs(cc))) and 0 < j < len(cc) - 1
    d = 0.0
    if 0 < j < len(cc) - 1:
        den = cc[j - 1] - 2 * cc[j] + cc[j + 1]
        d = 0.5 * (cc[j - 1] - cc[j + 1]) / den if den else 0.0
    return j + d - search, bool(locked)
