"""How far off are Whisper's word end times? Compare them with real pauses in the audio.

At every pause of 250 ms or more, the sound's end is known from the energy, so
the nearest Whisper word end gives one measurement of the error.
"""
import numpy as np

import data
from realtime import word_times

errors = []
for testset, count in (("fleurs", 40),):
    clips = data.load(testset, count)
    aligned = word_times(testset, count, clips)
    for clip_id, audio, _ in clips:
        frames = audio[:len(audio) // 160 * 160].reshape(-1, 160)
        level = 10 * np.log10(np.convolve((frames ** 2).mean(axis=1), np.ones(3) / 3, "same") + 1e-12)
        loud = level > np.percentile(level, 95) - 30
        changes = np.flatnonzero(np.diff(loud.astype(int)))
        for stop, resume in zip(changes, changes[1:]):
            if loud[stop] and resume - stop >= 25:
                ends = np.array([end for _, end in aligned[clip_id]])
                error = ends[np.abs(ends - (stop + 1) * 0.01).argmin()] - (stop + 1) * 0.01
                if abs(error) < 0.5:
                    errors.append(error)
errors = 1000 * np.array(errors)
print(f"n={len(errors)} whisper minus energy, ms: median={np.median(errors):.0f} "
      f"p5={np.percentile(errors, 5):.0f} p95={np.percentile(errors, 95):.0f} median abs={np.median(abs(errors)):.0f}")
