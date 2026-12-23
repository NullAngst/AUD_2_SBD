"""Find songs in a long unsplit recording, using another recording that has them one by one.

Subsequence time warping on slow chroma features: each known song is looked for in set order, from a
little before where the last one ended to a couple of minutes past it. Starting the chroma at C3 leaves
a boomy recording's bass out without a filter. The match cost says how sure it is; in testing every one
of 72 songs in three long recordings was found, at a cost of 0.05 to 0.065 at the median and never over
0.10.
"""
import numpy as np

from aud_2_sbd import constants
from aud_2_sbd.core import beat_map

SR = constants.BEAT_SR
HOP = constants.LOCATE_HOP


def features(mono):
    """Unit-length slow chroma of mono audio at BEAT_SR."""
    import librosa
    c = librosa.feature.chroma_cens(y=mono, sr=SR, hop_length=HOP, bins_per_octave=constants.LOCATE_BINS, win_len_smooth=11,
                                    fmin=librosa.note_to_hz(constants.LOCATE_FMIN), n_octaves=constants.LOCATE_OCTAVES)
    return c / (np.linalg.norm(c, axis=0, keepdims=True) + 1e-9)


def features_of(audio, sr, chunk_s=300.0):
    """The same for a (memmapped) recording of any length, in chunks with some overlap."""
    n, step = audio.shape[0], int(chunk_s * sr)
    pad = int(20 * HOP * sr / SR)                    # whole feature frames either side, dropped again
    out, per = [], HOP * sr / SR
    for i in range(0, n, step):
        a, b = max(0, i - pad), min(n, i + step + pad)
        f = features(beat_map.to_rate(audio[a:b], sr))
        k0, k1 = int(round((i - a) / per)), int(round((min(i + step, n) - a) / per))
        out.append(f[:, k0:k1])
    return np.concatenate(out, axis=1)


def find(song, show, start_s=0.0, end_s=None):
    """(start s, end s, cost) of one song's features inside a show's, looking between two times."""
    import librosa
    fr = HOP / SR
    a = max(0, int(start_s / fr))
    b = show.shape[1] if end_s is None else min(show.shape[1], int(end_s / fr))
    if b - a < song.shape[1] // 3 or song.shape[1] < 4:
        return None
    cost, path = librosa.sequence.dtw(X=song, Y=show[:, a:b], subseq=True, metric="cosine",
                                      step_sizes_sigma=np.array([[1, 1], [1, 2], [2, 1]]),
                                      weights_add=np.array([0, 0.05, 0.05]))
    path = path[::-1]
    return (a + path[0, 1]) * fr, (a + path[-1, 1]) * fr, float(cost[-1, path[-1, 1]] / song.shape[1])


def locate(songs, show, progress=None):
    """songs: [(title, features)] in set order. Returns [{'title', 'start', 'end', 'cost', 'sure'}] for the
    ones found, in the show's order of playing them. A song over LOCATE_MAX_COST is reported but not
    trusted, and the search goes on from where the last sure one ended."""
    out, at = [], 0.0
    fr = HOP / SR
    for k, (title, f) in enumerate(songs):
        length = f.shape[1] * fr
        hit = find(f, show, at - constants.LOCATE_BACK_S,
                   at + constants.LOCATE_AHEAD_S + constants.LOCATE_LENGTH_FACTOR * length)
        if hit:
            sure = hit[2] <= constants.LOCATE_MAX_COST
            out.append({"title": title, "start": hit[0], "end": hit[1], "cost": round(hit[2], 4), "sure": sure})
            if sure:
                at = hit[1]
        if progress:
            progress((k + 1) / len(songs))
    return out
