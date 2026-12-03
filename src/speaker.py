"""Active-speaker detection by mouth movement.

Position alone cannot tell a talker from a listener, so each candidate seat
is scored on how much its mouth actually moves: MediaPipe FaceLandmarker
blendshapes (jawOpen / mouth funnel-pucker) sampled over the scene, scored
by variance. A listener's mouth is near-static; a talker's jawOpen swings.
The seat with the most mouth motion wins the frame."""
import statistics

import cv2
import numpy as np

from .config import MODELS_DIR

LANDMARKER_MODEL = MODELS_DIR / "face_landmarker.task"
MOUTH_SHAPES = ("jawOpen", "mouthFunnel", "mouthPucker", "mouthStretchLeft")
SPEAK_SAMPLE_FPS = 5.0
CROP_PAD = 3.0          # seat box = face width * this, so the whole head fits


def _landmarker():
    from mediapipe.tasks import python as mp_python
    from mediapipe.tasks.python import vision

    opts = vision.FaceLandmarkerOptions(
        base_options=mp_python.BaseOptions(
            model_asset_path=str(LANDMARKER_MODEL)),
        output_face_blendshapes=True,
        num_faces=1,
    )
    return vision.FaceLandmarker.create_from_options(opts)


def _jaw_open(landmarker, rgb_crop) -> float | None:
    import mediapipe as mp

    # MediaPipe silently returns no detection for non-contiguous arrays
    # (a plain numpy slice), so every crop must be materialized first.
    mp_img = mp.Image(image_format=mp.ImageFormat.SRGB,
                      data=np.ascontiguousarray(rgb_crop))
    res = landmarker.detect(mp_img)
    if not res.face_blendshapes:
        return None
    scores = {c.category_name: c.score for c in res.face_blendshapes[0]}
    return sum(scores.get(k, 0.0) for k in MOUTH_SHAPES)


def speaker_activity(video_path: str, seats: list[dict],
                     t0: float, t1: float) -> list[float]:
    """Return one activity score per seat (higher = more mouth movement)."""
    if len(seats) < 2:
        return [1.0] * len(seats)

    cap = cv2.VideoCapture(str(video_path))
    lm = _landmarker()
    series: list[list[float]] = [[] for _ in seats]
    step = 1.0 / SPEAK_SAMPLE_FPS
    t = t0
    while t < t1:
        cap.set(cv2.CAP_PROP_POS_MSEC, t * 1000)
        ok, frame = cap.read()
        if not ok:
            break
        fh, fw = frame.shape[:2]
        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        for i, seat in enumerate(seats):
            box = max(seat["w"] * CROP_PAD, 0.12)
            x0 = int(max(0, (seat["cx"] - box / 2) * fw))
            x1 = int(min(fw, (seat["cx"] + box / 2) * fw))
            cy = seat.get("cy", 0.45)
            y0 = int(max(0, (cy - box * fw / fh / 2) * fh))
            y1 = int(min(fh, (cy + box * fw / fh / 2) * fh))
            if x1 - x0 < 24 or y1 - y0 < 24:
                continue
            crop = rgb[y0:y1, x0:x1]
            scale = max(1.0, 192 / max(1, crop.shape[1]))
            if scale > 1.0:
                crop = cv2.resize(crop, None, fx=scale, fy=scale,
                                  interpolation=cv2.INTER_LINEAR)
            v = _jaw_open(lm, crop)
            if v is not None:
                series[i].append(v)
        t += step
    cap.release()
    lm.close()

    out = []
    for s in series:
        if len(s) < 3:
            out.append(0.0)
        else:
            # movement, not absolute openness: stdev + mean abs frame delta
            deltas = [abs(b - a) for a, b in zip(s, s[1:])]
            out.append(statistics.pstdev(s) + statistics.mean(deltas))
    return out
