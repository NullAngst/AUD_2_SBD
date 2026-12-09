"""Measure an audience recording against a soundboard of the same show, without the GUI.

Usage: python3 tools/check_reference_pair.py <aud_file> <sbd_file> [--sr 22050]

Prints what the matrix would see: the AUD's speed against the SBD, where it starts on the SBD's
clock, how far the drift wanders once the straight-line speed is removed, and the per third-octave
level difference (SBD minus AUD, mids normalized). Use it to check a new tape pair before a session,
or to check the matrix code against a pair you know.
"""
import argparse
import shutil
import sys
import tempfile
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from aud_2_sbd.core import (analyze_spectrum, input_decode, matrix_drift_track, matrix_place,  # noqa: E402
                            matrix_speed_sweep, matrix_warp)


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("aud")
    ap.add_argument("sbd")
    ap.add_argument("--sr", type=int, default=22050, help="analysis sample rate (default 22050)")
    args = ap.parse_args()

    sr = args.sr
    sbd = input_decode.decode_to_array(args.sbd, sr, 2).astype(np.float32)
    aud = input_decode.decode_to_array(args.aud, sr, 2).astype(np.float32)
    print(f"SBD {len(sbd) / sr:.1f} s, AUD {len(aud) / sr:.1f} s at {sr} Hz")

    env_s = matrix_speed_sweep.envelope(sbd, sr)
    env_a = matrix_speed_sweep.envelope(aud, sr)
    p = matrix_place.place_files(env_s, [env_a], [len(aud) / sr])[0]
    pct = (p["speed"] - 1) * 100
    print(f"Speed: AUD runs {pct:+.4f}% against the SBD ({'confident' if p['confident'] else 'NOT confident'})")
    print(f"AUD starts at {p['start']:.3f} s on the SBD clock")

    runs = matrix_place.join_runs([p], [len(aud) / sr])
    tmp = Path(tempfile.mkdtemp(prefix="aud2sbd_check_"))
    work = tmp / "aud.npy"
    try:
        moved, weight = matrix_warp.render(aud, runs, sr, work, len(sbd))
        cov = np.load(weight, mmap_mode="r")[:, 0] > 0.5
        times, offs, scores = matrix_drift_track.track(sbd, moved, cov, sr)
        t, o, conf = matrix_drift_track.smooth(times, offs, scores)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    if len(o):
        print(f"Drift after the speed fit: {np.ptp(o) * 1000:.1f} ms peak to peak, "
              f"{conf * 100:.0f}% of windows confident")
    else:
        print("Drift: not enough overlap to track")

    f, p_s = analyze_spectrum.ltas(sbd, sr)
    _, p_a = analyze_spectrum.ltas(aud, sr)
    bands, ls = analyze_spectrum.third_octave_bands(f, p_s, sr)
    _, la = analyze_spectrum.third_octave_bands(f, p_a, sr)
    diff = analyze_spectrum.normalize_mid(bands, ls) - analyze_spectrum.normalize_mid(bands, la)
    print("Band (Hz)  SBD minus AUD (dB)")
    for b, d in zip(bands, diff):
        print(f"{b:9.0f}  {d:+6.1f}")


if __name__ == "__main__":
    main()
