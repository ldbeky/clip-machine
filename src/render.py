"""Stage 8-9: cut, reframe, burn captions, master audio, encode.
Single ffmpeg pass for video (trim + expression crop + scale + subs),
then a measured two-pass loudnorm to -14 LUFS / -1.5 dBTP."""
import json
import subprocess
import sys
from pathlib import Path

from .config import (CLIPS_DIR, DUCK_ATTACK, DUCK_RATIO, DUCK_RELEASE,
                     DUCK_THRESHOLD, ENCODE_ARGS, FFMPEG, LOUDNORM_I,
                     LOUDNORM_LRA, LOUDNORM_TP, MUSIC_BED_DB, OUT_H, OUT_W)
from .reframe import crop_plan, crop_x_expr


def _measure_loudness(path: Path, start: float, end: float,
                      extra_in: list[str] | None = None) -> dict:
    cmd = [FFMPEG, "-hide_banner", "-nostats",
           "-ss", str(start), "-to", str(end), "-i", str(path),
           "-af", f"loudnorm=I={LOUDNORM_I}:TP={LOUDNORM_TP}:"
                  f"LRA={LOUDNORM_LRA}:print_format=json",
           "-f", "null", "-"]
    r = subprocess.run(cmd, capture_output=True, text=True)
    tail = r.stderr[r.stderr.rfind("{"):r.stderr.rfind("}") + 1]
    return json.loads(tail)


def render_clip(video_path: str, start: float, end: float,
                out_name: str, ass_path: str | None = None,
                music_path: str | None = None) -> Path:
    video_path = Path(video_path)
    out = CLIPS_DIR / f"{out_name}.mp4"
    out.parent.mkdir(parents=True, exist_ok=True)

    plan = crop_plan(str(video_path), start, end)
    xexpr = crop_x_expr(plan)
    crop_w, src_h = plan["crop_w"], plan["src_h"]

    vf = (f"crop={crop_w}:{src_h}:x='{xexpr}':y=0,"
          f"scale={OUT_W}:{OUT_H}:flags=lanczos,format=yuv420p")
    if ass_path:
        ass_escaped = str(ass_path).replace(":", "\\:").replace("'", "\\'")
        vf += f",ass='{ass_escaped}'"

    m = _measure_loudness(video_path, start, end)
    ln = (f"loudnorm=I={LOUDNORM_I}:TP={LOUDNORM_TP}:LRA={LOUDNORM_LRA}:"
          f"measured_I={m['input_i']}:measured_TP={m['input_tp']}:"
          f"measured_LRA={m['input_lra']}:measured_thresh={m['input_thresh']}:"
          f"offset={m['target_offset']}:linear=true")

    cmd = [FFMPEG, "-y", "-hide_banner", "-loglevel", "error",
           "-ss", str(start), "-to", str(end), "-i", str(video_path)]

    if music_path:
        cmd += ["-stream_loop", "-1", "-i", str(music_path)]
        fc = (f"[0:a]asplit=2[vo][sc];"
              f"[1:a]volume={MUSIC_BED_DB}dB[mb];"
              f"[mb][sc]sidechaincompress=threshold={DUCK_THRESHOLD}:"
              f"ratio={DUCK_RATIO}:attack={DUCK_ATTACK}:"
              f"release={DUCK_RELEASE}:knee=4[duck];"
              f"[vo][duck]amix=inputs=2:duration=first:normalize=0[mix];"
              f"[mix]{ln},aresample=48000[aout]")
        cmd += ["-filter_complex", fc, "-map", "0:v", "-map", "[aout]",
                "-shortest"]
    else:
        cmd += ["-af", f"{ln},aresample=48000"]

    cmd += ["-vf", vf] if not music_path else ["-vf", vf]
    cmd += ENCODE_ARGS + [str(out)]
    subprocess.run(cmd, check=True)
    print(f"clip: {out}")
    return out


if __name__ == "__main__":
    render_clip(sys.argv[1], float(sys.argv[2]), float(sys.argv[3]),
                sys.argv[4],
                ass_path=sys.argv[5] if len(sys.argv) > 5 else None,
                music_path=sys.argv[6] if len(sys.argv) > 6 else None)
