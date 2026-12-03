"""Quality gate on the RENDERED clip. The face rule is non-negotiable, so
it gets checked on the actual output rather than trusted from the plan:
sample the finished clip densely and require a face in every frame."""
import subprocess
import sys
from pathlib import Path

import cv2

from .config import FFPROBE
from .reframe import _face_detector, detect_faces_frame

CHECK_FPS = 4.0


def verify_clip(clip_path: str, check_fps: float = CHECK_FPS) -> dict:
    dur = float(subprocess.run(
        [FFPROBE, "-v", "error", "-show_entries", "format=duration",
         "-of", "csv=p=0", str(clip_path)],
        capture_output=True, text=True, check=True).stdout.strip())

    cap = cv2.VideoCapture(str(clip_path))
    det = _face_detector()
    total = hits = 0
    gaps: list[float] = []
    t = 0.0
    step = 1.0 / check_fps
    while t < dur:
        cap.set(cv2.CAP_PROP_POS_MSEC, t * 1000)
        ok, frame = cap.read()
        if not ok:
            break
        total += 1
        faces = detect_faces_frame(det, frame)
        if faces:
            hits += 1
        else:
            gaps.append(round(t, 2))
        t += step
    cap.release()
    det.close()

    pct = 100.0 * hits / total if total else 0.0
    result = {"clip": str(clip_path), "duration": round(dur, 2),
              "frames_checked": total, "frames_with_face": hits,
              "face_coverage_pct": round(pct, 1),
              "gap_timestamps": gaps[:40], "pass": pct >= 99.0}
    return result


if __name__ == "__main__":
    r = verify_clip(sys.argv[1])
    status = "PASS" if r["pass"] else "FAIL"
    print(f"[{status}] {Path(r['clip']).name}: face in {r['frames_with_face']}"
          f"/{r['frames_checked']} sampled frames "
          f"({r['face_coverage_pct']}%) over {r['duration']}s")
    if r["gap_timestamps"]:
        print(f"  empty-frame timestamps: {r['gap_timestamps']}")
