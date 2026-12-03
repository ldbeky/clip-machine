"""Multi-segment (jump-cut) clip rendering: the gate's #1 prescription is
usually 'cut the drag', so clips are lists of (start, end) source segments
concatenated into one timeline. Crop planning runs per segment; captions get
their word times remapped onto the concatenated timeline."""
import json
import subprocess
import sys
from pathlib import Path

from .config import (BED_BELOW_SPEECH_DB, CLIPS_DIR, DUCK_ATTACK, DUCK_RATIO,
                     DUCK_RELEASE, DUCK_THRESHOLD, ENCODE_ARGS, FFMPEG,
                     LOUDNORM_I, LOUDNORM_LRA, LOUDNORM_TP, MUSIC_BED_DB,
                     OUT_H, OUT_W)
from .reframe import crop_plan, crop_x_expr


def prune_silences(transcript: dict, span: tuple[float, float],
                   max_gap: float = 0.6, pad_in: float = 0.18,
                   pad_out: float = 0.12) -> list[tuple[float, float]]:
    """Split a source span into sub-segments that skip speech gaps longer
    than max_gap seconds, using word timestamps. Dead air is a turn-off."""
    a, b = span
    words = sorted((w for seg in transcript["segments"] for w in seg["words"]
                    if a <= w["s"] < b), key=lambda w: w["s"])
    if not words:
        return [span]
    segs = []
    cur_start = max(a, words[0]["s"] - pad_in)
    prev_end = words[0]["e"]
    for w in words[1:]:
        if w["s"] - prev_end > max_gap:
            segs.append((cur_start, min(prev_end + pad_out, b)))
            cur_start = max(w["s"] - pad_in, prev_end + pad_out)
        prev_end = min(w["e"], b)
    segs.append((cur_start, min(prev_end + pad_out, b)))
    # merge segments separated by less than 0.25s (not worth a cut)
    merged = [list(segs[0])]
    for s, e in segs[1:]:
        if s - merged[-1][1] < 0.25:
            merged[-1][1] = e
        else:
            merged.append([s, e])
    return [(round(s, 3), round(e, 3)) for s, e in merged if e - s > 0.2]


def remap_words(transcript: dict, segments: list[tuple[float, float]]) -> list[dict]:
    """Collect words inside each segment; shift onto the concat timeline."""
    out, offset = [], 0.0
    for (a, b) in segments:
        for seg in transcript["segments"]:
            for w in seg["words"]:
                if a <= w["s"] < b:
                    out.append({"w": w["w"],
                                "s": w["s"] - a + offset,
                                "e": min(w["e"], b) - a + offset})
        offset += b - a
    return out


def _audio_graph(segments, music: bool, loudnorm_args: str,
                 bed_db: float = MUSIC_BED_DB,
                 split_out: bool = False) -> str:
    """split_out leaves [vo] and [duck] exposed for measurement instead of
    mixing them, so the bed level can be calibrated against real speech."""
    parts, labels = [], []
    for i, (a, b) in enumerate(segments):
        parts.append(f"[0:a]atrim={a}:{b},asetpts=PTS-STARTPTS[a{i}]")
        labels.append(f"[a{i}]")
    parts.append(f"{''.join(labels)}concat=n={len(segments)}:v=0:a=1[ca]")
    if music:
        parts.append("[ca]asplit=2[vo][sc]")
        parts.append(f"[1:a]volume={bed_db}dB[mb]")
        parts.append(f"[mb][sc]sidechaincompress=threshold={DUCK_THRESHOLD}:"
                     f"ratio={DUCK_RATIO}:attack={DUCK_ATTACK}:"
                     f"release={DUCK_RELEASE}:knee=4[duck]")
        if split_out:
            return ";".join(parts)
        parts.append("[vo][duck]amix=inputs=2:duration=first:normalize=0[mix]")
        parts.append(f"[mix]{loudnorm_args},aresample=48000[aout]")
    else:
        parts.append(f"[ca]{loudnorm_args},aresample=48000[aout]")
    return ";".join(parts)


def calibrate_bed_gain(video_path: str, segments, music_path: str,
                       nominal_db: float = MUSIC_BED_DB) -> float:
    """Return the bed gain that puts the music BED_BELOW_SPEECH_DB under the
    speech, measured through the real duck chain rather than assumed. A
    fixed gain cannot work: it ignores how loud the source speech and the
    generated track happen to be, and the ducker removes more on top."""
    import tempfile

    import numpy as np

    from .music import loudness_series

    with tempfile.TemporaryDirectory() as td:
        v_path, m_path = f"{td}/v.wav", f"{td}/m.wav"
        graph = _audio_graph(segments, True, "anull", bed_db=nominal_db,
                             split_out=True)
        subprocess.run(
            [FFMPEG, "-y", "-v", "error", "-i", str(video_path),
             "-stream_loop", "-1", "-i", str(music_path),
             "-filter_complex", graph,
             "-map", "[vo]", v_path, "-map", "[duck]", m_path],
            check=True)
        v = np.array([x[1] for x in loudness_series(v_path)])
        m = np.array([x[1] for x in loudness_series(m_path)])
    if not len(v) or not len(m):
        return nominal_db
    n = min(len(v), len(m))
    measured = float(v[:n].mean() - m[:n].mean())
    correction = measured - BED_BELOW_SPEECH_DB
    gain = nominal_db + correction
    print(f"[bed] measured {measured:.1f} dB under speech at {nominal_db:.1f} dB "
          f"-> using {gain:.1f} dB for a {BED_BELOW_SPEECH_DB:.0f} dB target")
    return round(gain, 1)


def _video_graph(video_path: str, segments, ass_path: str | None) -> str:
    parts, labels = [], []
    for i, (a, b) in enumerate(segments):
        plan = crop_plan(video_path, a, b)
        xexpr = crop_x_expr(plan)
        parts.append(f"[0:v]trim={a}:{b},setpts=PTS-STARTPTS,"
                     f"crop={plan['crop_w']}:{plan['src_h']}:x='{xexpr}':y=0[v{i}]")
        labels.append(f"[v{i}]")
    chain = f"{''.join(labels)}concat=n={len(segments)}:v=1:a=0[cv];" \
            f"[cv]scale={OUT_W}:{OUT_H}:flags=lanczos,format=yuv420p"
    if ass_path:
        esc = str(ass_path).replace(":", "\\:").replace("'", "\\'")
        chain += f",ass='{esc}'"
    return ";".join(parts) + ";" + chain + "[vout]"


def render_segments(video_path: str, segments: list[tuple[float, float]],
                    out_name: str, ass_path: str | None = None,
                    music_path: str | None = None) -> Path:
    video_path = str(video_path)
    out = CLIPS_DIR / f"{out_name}.mp4"
    out.parent.mkdir(parents=True, exist_ok=True)

    base_in = [FFMPEG, "-hide_banner", "-i", video_path]
    bed_db = MUSIC_BED_DB
    if music_path:
        base_in += ["-stream_loop", "-1", "-i", str(music_path)]
        bed_db = calibrate_bed_gain(video_path, segments, music_path)

    # pass 1: measure loudness of the mixed audio graph
    measure = f"loudnorm=I={LOUDNORM_I}:TP={LOUDNORM_TP}:LRA={LOUDNORM_LRA}:print_format=json"
    g1 = _audio_graph(segments, bool(music_path), measure, bed_db=bed_db)
    r = subprocess.run(base_in + ["-nostats", "-filter_complex", g1,
                                  "-map", "[aout]", "-f", "null", "-"],
                      capture_output=True, text=True)
    m = json.loads(r.stderr[r.stderr.rfind("{"):r.stderr.rfind("}") + 1])

    ln = (f"loudnorm=I={LOUDNORM_I}:TP={LOUDNORM_TP}:LRA={LOUDNORM_LRA}:"
          f"measured_I={m['input_i']}:measured_TP={m['input_tp']}:"
          f"measured_LRA={m['input_lra']}:measured_thresh={m['input_thresh']}:"
          f"offset={m['target_offset']}:linear=true")

    # pass 2: full render
    graph = (_video_graph(video_path, segments, ass_path) + ";" +
             _audio_graph(segments, bool(music_path), ln, bed_db=bed_db))
    cmd = base_in + ["-y", "-loglevel", "error", "-filter_complex", graph,
                     "-map", "[vout]", "-map", "[aout]"] + ENCODE_ARGS + [str(out)]
    subprocess.run(cmd, check=True)
    print(f"clip: {out}")
    return out


if __name__ == "__main__":
    # usage: python -m src.multicut video.mp4 "65.8-103.3,121.3-141.8" name [ass] [music]
    segs = [tuple(map(float, p.split("-"))) for p in sys.argv[2].split(",")]
    render_segments(sys.argv[1], segs, sys.argv[3],
                    ass_path=sys.argv[4] if len(sys.argv) > 4 else None,
                    music_path=sys.argv[5] if len(sys.argv) > 5 else None)
