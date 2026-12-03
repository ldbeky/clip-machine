"""Music bed preparation.

Research position for talking-head clips: the bed is seasoning. It sits
18-20 dB under speech, it must not swell into the voice, and any lift is
saved for the payoff. So a bed is not used raw from 0:00 - the steadiest
window of the track is selected (a section with low loudness variance
fights the voice least), faded, and optionally lifted under the ending."""
import json
import math
import subprocess
import sys
from pathlib import Path

import numpy as np

from .config import FFMPEG

ANALYSIS_SR = 8000
WINDOW_S = 1.0


def loudness_series(path: str) -> list[tuple[float, float]]:
    """[(t, RMS dBFS)] per second, decoded straight from PCM.
    RMS rather than LUFS: this is used for RELATIVE steadiness within one
    track, where a simple energy measure is sufficient and dependable."""
    r = subprocess.run(
        [FFMPEG, "-v", "error", "-i", str(path), "-ac", "1",
         "-ar", str(ANALYSIS_SR), "-f", "s16le", "-"],
        capture_output=True, check=True)
    a = np.frombuffer(r.stdout, dtype=np.int16).astype(np.float32) / 32768.0
    n = int(ANALYSIS_SR * WINDOW_S)
    out = []
    for i in range(0, len(a) - n, n):
        rms = float(np.sqrt(np.mean(a[i:i + n] ** 2)))
        out.append((i / ANALYSIS_SR, 20 * math.log10(max(rms, 1e-6))))
    return out


def best_window(path: str, duration: float, nth: int = 0) -> tuple[float, dict]:
    """Start offset of the steadiest window of `duration` seconds.
    Steady = low variance in momentary loudness, so the bed does not swell
    over the voice; ties break toward the quieter window."""
    series = loudness_series(path)
    if len(series) < 8:
        return 0.0, {"reason": "too short to analyze"}
    step = series[1][0] - series[0][0] or 0.1
    n = max(4, int(duration / step))
    if n >= len(series):
        return 0.0, {"reason": "track shorter than clip"}

    scored = []
    for i in range(0, len(series) - n, max(1, int(1.0 / step))):
        win = [v for _, v in series[i:i + n]]
        mean = sum(win) / len(win)
        var = sum((v - mean) ** 2 for v in win) / len(win)
        scored.append((var - 0.15 * mean, series[i][0], mean, var))
    if not scored:
        return 0.0, {"reason": "no window"}
    scored.sort(key=lambda x: x[0])
    # nth-best NON-OVERLAPPING window, so batches of clips get varied music
    picked = []
    for sc, start, mean, var in scored:
        if all(abs(start - p[0]) >= duration * 0.5 for p in picked):
            picked.append((start, mean, var))
        if len(picked) > nth:
            break
    start, mean, var = picked[min(nth, len(picked) - 1)]
    return start, {"mean_dbfs": round(mean, 2), "variance": round(var, 2)}


def prepare_bed(path: str, duration: float, out_path: Path,
                fade_in: float = 1.2, fade_out: float = 1.8,
                lift_last: float = 0.0, lift_db: float = 3.0,
                nth: int = 0) -> Path:
    """Cut the steadiest window, fade it, and optionally lift the tail so
    the payoff lands on a small swell instead of a flat bed."""
    start, stats = best_window(path, duration, nth=nth)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    af = [f"afade=t=in:st=0:d={fade_in}",
          f"afade=t=out:st={max(0.1, duration - fade_out):.2f}:d={fade_out}"]
    if lift_last > 0:
        t0 = max(0.0, duration - lift_last)
        af.insert(1, f"volume=enable='gte(t,{t0:.2f})':volume={lift_db}dB")

    subprocess.run(
        [FFMPEG, "-y", "-hide_banner", "-loglevel", "error",
         "-ss", f"{start:.2f}", "-t", f"{duration:.2f}", "-i", str(path),
         "-af", ",".join(af), "-ar", "48000", "-ac", "2", str(out_path)],
        check=True)
    print(f"bed: {out_path.name} from {start:.1f}s of {Path(path).name} "
          f"({stats})")
    return out_path


def pick_bed(candidates: list[str], duration: float) -> tuple[str, dict]:
    """Choose the track whose steadiest window is steadiest overall."""
    scored = []
    for c in candidates:
        _, st = best_window(c, duration)
        scored.append((st.get("variance", 9e9), c, st))
    scored.sort(key=lambda x: x[0])
    return scored[0][1], scored[0][2]


if __name__ == "__main__":
    dur = float(sys.argv[1])
    beds = sys.argv[2:]
    choice, stats = pick_bed(beds, dur)
    print(json.dumps({"chosen": choice, "stats": stats}, indent=1))
