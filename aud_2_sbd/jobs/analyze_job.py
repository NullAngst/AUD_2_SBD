"""Analyze: loudness, peaks, clipping, dropouts, stereo, spectrum against the target, resonances,
then suggestions the user can apply or ignore."""
import numpy as np

from aud_2_sbd.core import (analyze_clipping, analyze_dropouts, analyze_loudness, analyze_spectrum, analyze_stereo,
                            suggest_settings, target_curve, working_file)


def run(ctx, audio_path, sr, target_points=None):
    x = working_file.open_read(audio_path)
    ctx.status("Measuring loudness")
    report = analyze_loudness.analyze(x, sr)
    ctx.progress(0.25)
    ctx.status("Looking for clipping and dropouts")
    report.update(analyze_clipping.analyze(x, sr))
    drop = analyze_dropouts.analyze(x, sr)
    report["dropouts_short"], report["dropouts_long"] = drop["short"], drop["long"]
    ctx.progress(0.45)
    ctx.status("Checking stereo")
    report.update(analyze_stereo.analyze(x))
    ctx.progress(0.6)
    ctx.status("Measuring the spectrum")
    f, p = analyze_spectrum.ltas(x, sr)
    bands, levels = analyze_spectrum.third_octave_bands(f, p, sr)
    report["bands_hz"] = bands.tolist()
    report["bands_db_norm"] = analyze_spectrum.normalize_mid(bands, levels).tolist()
    points = target_points or target_curve.DEFAULT_POINTS
    report["target_db"] = target_curve.curve_at(bands, points).tolist()
    report["resonances"] = analyze_spectrum.resonances(f, p)
    report["ltas_hz"] = f[::4].tolist()
    report["ltas_db"] = analyze_spectrum.to_db(p)[::4].tolist()
    ctx.progress(0.9)
    report["suggestions"] = suggest_settings.suggest(report, points)
    report["duration_s"] = x.shape[0] / sr
    ctx.progress(1.0)
    return {k: (float(v) if isinstance(v, (np.floating,)) else v) for k, v in report.items()}
