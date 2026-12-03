"""Stage 6: face-centered 9:16 reframe.
Scene detection first (a crop must never cross a cut). Face detection uses
MediaPipe short-range with a tiled fallback: wide two-shots have small faces
the full-frame pass misses, so undetected frames are re-scanned in
overlapping zoomed strips. Selection rule: largest face wins, with a
continuity preference for the side that was just framed solo (proxy for the
active speaker until Light-ASD lands). A face-less scene inherits the
nearest face-bearing scene's crop; the frame NEVER defaults to empty center
when any face exists in the clip."""
import json
import statistics
import subprocess
import sys
from pathlib import Path

import cv2
import numpy as np

from .config import (DEADBAND_FRAC, EMA_ALPHA, FACE_SAMPLE_FPS, FFPROBE,
                     MODELS_DIR, SCENE_MIN_LEN_S, WORK_DIR)

FACE_MODEL = MODELS_DIR / "blaze_face_short_range.tflite"
MIN_CONF = 0.4
TILE_UPSCALE_TO = 512      # small faces need magnification to be detectable


def _square_tiles(w: int, h: int) -> list[tuple[int, int, int, int]]:
    """Overlapping square tiles covering the frame. Square matters: the
    detector expects roughly square input, so strip-shaped tiles of a
    portrait frame hide small faces instead of revealing them."""
    side = min(w, h)
    boxes = []
    if w >= h:
        xs = [0, max(0, (w - side) // 2), w - side]
        boxes = [(x, 0, x + side, side) for x in sorted(set(xs))]
    else:
        ys = [0, max(0, (h - side) // 2), h - side]
        boxes = [(0, y, side, y + side) for y in sorted(set(ys))]
    # a centered half-scale tile catches faces too small for the full tiles
    hs = side // 2
    cx, cy = w // 2, h // 2
    boxes.append((max(0, cx - hs), max(0, cy - hs),
                  min(w, cx + hs), min(h, cy + hs)))
    return boxes


def video_meta(video_path: str) -> dict:
    probe = subprocess.run(
        [FFPROBE, "-v", "error", "-select_streams", "v:0",
         "-show_entries", "stream=width,height,r_frame_rate,duration",
         "-of", "json", str(video_path)],
        capture_output=True, text=True, check=True)
    s = json.loads(probe.stdout)["streams"][0]
    num, den = s["r_frame_rate"].split("/")
    return {"w": int(s["width"]), "h": int(s["height"]),
            "fps": float(num) / float(den),
            "duration": float(s.get("duration") or 0)}


def detect_scenes(video_path: str, start: float = 0.0,
                  end: float | None = None) -> list[tuple[float, float]]:
    from scenedetect import AdaptiveDetector, open_video, SceneManager

    video = open_video(str(video_path))
    if start:
        video.seek(start)
    sm = SceneManager()
    sm.add_detector(AdaptiveDetector())
    sm.detect_scenes(video, end_time=end)
    scenes = [(s.get_seconds(), e.get_seconds())
              for s, e in sm.get_scene_list()]
    if not scenes:
        scenes = [(start, end if end is not None else video_meta(video_path)["duration"])]
    merged: list[list[float]] = []
    for s, e in scenes:
        if merged and (e - s) < SCENE_MIN_LEN_S:
            merged[-1][1] = e
        else:
            merged.append([s, e])
    return [(s, e) for s, e in merged]


def _face_detector():
    from mediapipe.tasks import python as mp_python
    from mediapipe.tasks.python import vision

    opts = vision.FaceDetectorOptions(
        base_options=mp_python.BaseOptions(model_asset_path=str(FACE_MODEL)),
        min_detection_confidence=MIN_CONF)
    return vision.FaceDetector.create_from_options(opts)


def _detect_rgb(detector, rgb) -> list[dict]:
    import mediapipe as mp

    mp_img = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
    res = detector.detect(mp_img)
    fh, fw = rgb.shape[:2]
    out = []
    for d in res.detections:
        bb = d.bounding_box
        out.append({"cx": (bb.origin_x + bb.width / 2) / fw,
                    "cy": (bb.origin_y + bb.height / 2) / fh,
                    "w": bb.width / fw})
    return out


def detect_faces_frame(detector, frame) -> list[dict]:
    """Full-frame pass, then tiled fallback for small faces in wide shots.
    Returns normalized face dicts {cx, cy, w} in FRAME coordinates."""
    rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
    faces = _detect_rgb(detector, rgb)
    if faces:
        return faces
    fh, fw = rgb.shape[:2]
    found: list[dict] = []
    for (x0, y0, x1, y1) in _square_tiles(fw, fh):
        sub = np.ascontiguousarray(rgb[y0:y1, x0:x1])
        if sub.shape[0] < 16 or sub.shape[1] < 16:
            continue
        scale = TILE_UPSCALE_TO / max(sub.shape[0], sub.shape[1])
        if scale > 1.0:
            sub = cv2.resize(sub, None, fx=scale, fy=scale,
                             interpolation=cv2.INTER_LINEAR)
        tw, th = x1 - x0, y1 - y0
        for f in _detect_rgb(detector, sub):
            cx = (x0 + f["cx"] * tw) / fw
            cy = (y0 + f["cy"] * th) / fh
            w = f["w"] * tw / fw
            if not any(abs(cx - g["cx"]) < 0.04 and abs(cy - g["cy"]) < 0.06
                       for g in found):
                found.append({"cx": cx, "cy": cy, "w": w})
    return found


def sample_faces(video_path: str, t0: float, t1: float) -> list[dict]:
    """[{t, faces: [{cx, cy, w}]}] sampled at FACE_SAMPLE_FPS."""
    cap = cv2.VideoCapture(str(video_path))
    detector = _face_detector()
    out = []
    step = 1.0 / FACE_SAMPLE_FPS
    t = t0
    while t < t1:
        cap.set(cv2.CAP_PROP_POS_MSEC, t * 1000)
        ok, frame = cap.read()
        if not ok:
            break
        out.append({"t": round(t, 3),
                    "faces": detect_faces_frame(detector, frame)})
        t += step
    cap.release()
    detector.close()
    return out


def _cluster_seats(samples: list[dict]) -> list[dict]:
    """Group every detected face across a scene's samples into positional
    'seats' (1D clusters on cx with a 0.12 gap threshold). Returns
    [{cx, w, count, points: [{t, cx}]}] sorted by count desc."""
    all_faces = [{"t": s["t"], "cx": f["cx"], "cy": f["cy"], "w": f["w"]}
                 for s in samples for f in s["faces"]]
    if not all_faces:
        return []
    all_faces.sort(key=lambda f: f["cx"])
    clusters, cur = [], [all_faces[0]]
    for f in all_faces[1:]:
        if f["cx"] - cur[-1]["cx"] > 0.12:
            clusters.append(cur)
            cur = [f]
        else:
            cur.append(f)
    clusters.append(cur)
    seats = []
    for c in clusters:
        pts = sorted(c, key=lambda f: f["t"])
        seats.append({"cx": statistics.median(f["cx"] for f in c),
                      "cy": statistics.median(f["cy"] for f in c),
                      "w": statistics.median(f["w"] for f in c),
                      "count": len(c),
                      "points": [{"t": f["t"], "cx": f["cx"]} for f in pts]})
    seats.sort(key=lambda s: -s["count"])
    return seats


def _choose_seat(seats: list[dict], prev_cx: float | None,
                 activity: list[float] | None = None) -> dict:
    """One seat per scene. The talking mouth wins; presence and face size
    decide when nobody is clearly speaking, with continuity breaking ties."""
    best_count = max(s["count"] for s in seats)
    contenders = [s for s in seats if s["count"] >= 0.4 * best_count]

    if activity and len(activity) == len(seats):
        scored = [(a, s) for a, s in zip(activity, seats) if s in contenders]
        if scored:
            scored.sort(key=lambda p: -p[0])
            top_a, top_seat = scored[0]
            runner = scored[1][0] if len(scored) > 1 else 0.0
            # decisive only if the mouth motion is real and clearly ahead
            if top_a > 0.02 and top_a > runner * 1.35:
                return top_seat

    if prev_cx is not None:
        near = [s for s in contenders if abs(s["cx"] - prev_cx) < 0.10]
        if near:
            return max(near, key=lambda s: s["count"] * s["w"])
    return max(contenders, key=lambda s: s["count"] * s["w"])


def crop_plan(video_path: str, clip_start: float, clip_end: float) -> dict:
    meta = video_meta(video_path)
    src_w, src_h = meta["w"], meta["h"]
    crop_w_px = int(src_h * 9 / 16)
    crop_frac = crop_w_px / src_w
    half = crop_frac / 2

    scenes = detect_scenes(video_path, clip_start, clip_end)
    plan = {"src_w": src_w, "src_h": src_h, "crop_w": crop_w_px,
            "clip_start": clip_start, "clip_end": clip_end, "scenes": []}

    prev_cx: float | None = None
    pending_no_face: list[int] = []          # scene indices awaiting a center

    for (s, e) in scenes:
        s, e = max(s, clip_start), min(e, clip_end)
        if e <= s:
            continue
        samples = sample_faces(video_path, s, e)
        seats = _cluster_seats(samples)
        idx = len(plan["scenes"])
        if not seats:
            # inherit later: previous scene's center, else next face-bearing
            plan["scenes"].append({"start": s, "end": e, "mode": "fixed",
                                   "cx": None})
            pending_no_face.append(idx)
            continue
        activity = None
        if len(seats) > 1:
            from .speaker import speaker_activity
            activity = speaker_activity(video_path, seats, s, e)
        seat = _choose_seat(seats, prev_cx, activity)
        seat_idx = seats.index(seat)
        prev_cx = seat["cx"]
        xs = [p["cx"] for p in seat["points"]]
        spread = max(xs) - min(xs)
        if spread < DEADBAND_FRAC * 3 or len(seat["points"]) < 4:
            entry = {"start": s, "end": e, "mode": "fixed",
                     "cx": min(max(seat["cx"], half), 1 - half),
                     "seats": len(seats),
                     "speaker_locked": bool(activity) and activity[seat_idx] ==
                     max(activity)}
        else:
            # the SAME person drifts within the shot: smooth-track them
            path, ema = [], xs[0]
            for p in seat["points"]:
                if abs(p["cx"] - ema) > DEADBAND_FRAC:
                    ema = ema + EMA_ALPHA * (p["cx"] - ema)
                path.append({"t": p["t"],
                             "cx": min(max(ema, half), 1 - half)})
            entry = {"start": s, "end": e, "mode": "track", "path": path}
        plan["scenes"].append(entry)
        # resolve any earlier face-less scenes with this scene's first center
        first_cx = entry["cx"] if entry["mode"] == "fixed" else entry["path"][0]["cx"]
        for pi in pending_no_face:
            if plan["scenes"][pi]["cx"] is None:
                plan["scenes"][pi]["cx"] = first_cx
        pending_no_face = []

    # face-less scenes at the tail: inherit the last known center
    last_cx = 0.5
    for sc in plan["scenes"]:
        if sc["mode"] == "fixed" and sc["cx"] is not None:
            last_cx = sc["cx"]
        elif sc["mode"] == "track":
            last_cx = sc["path"][-1]["cx"]
    for sc in plan["scenes"]:
        if sc["mode"] == "fixed" and sc["cx"] is None:
            sc["cx"] = min(max(last_cx, half), 1 - half)
            sc["no_face"] = True
    return plan


def crop_center_at(plan: dict, t: float) -> float:
    """Normalized crop center (0-1) at source time t, matching what the
    ffmpeg expression will do. Used to check face-in-crop coverage."""
    for sc in plan["scenes"]:
        if not (sc["start"] <= t <= sc["end"]):
            continue
        if sc["mode"] == "fixed":
            return sc["cx"]
        path = sc["path"]
        if t <= path[0]["t"]:
            return path[0]["cx"]
        for a, b in zip(path, path[1:]):
            if a["t"] <= t <= b["t"]:
                f = (t - a["t"]) / max(b["t"] - a["t"], 1e-6)
                return a["cx"] + (b["cx"] - a["cx"]) * f
        return path[-1]["cx"]
    return 0.5


MAX_EXPR_PIECES = 24        # ffmpeg's expression parser fails on deep nesting
QUANT_PX = 8                # crop moves below this are invisible anyway


def crop_x_expr(plan: dict) -> str:
    """Build the ffmpeg crop-x expression.

    Kept deliberately small: each piece becomes a nested if(), and ffmpeg's
    parser breaks well before the hundreds of points a 6fps path produces.
    Values are quantized and run-length collapsed, then decimated, and a
    scene falls back to a single fixed crop rather than emit a monster."""
    src_w, crop_w = plan["src_w"], plan["crop_w"]
    t0 = plan["clip_start"]
    lo, hi = 0, src_w - crop_w

    def px(cx: float) -> int:
        x = int(cx * src_w - crop_w / 2)
        return max(lo, min(x, hi))

    pieces: list[tuple[float, float, str]] = []
    for sc in plan["scenes"]:
        rel_s, rel_e = sc["start"] - t0, sc["end"] - t0
        if sc["mode"] == "fixed":
            pieces.append((rel_s, rel_e, str(px(sc["cx"]))))
            continue

        # quantize, then collapse consecutive identical levels into holds
        levels = [(p["t"] - t0, round(px(p["cx"]) / QUANT_PX) * QUANT_PX)
                  for p in sc["path"]]
        collapsed: list[tuple[float, int]] = []
        for t, x in levels:
            if not collapsed or collapsed[-1][1] != x:
                collapsed.append((t, x))
        # if it still won't fit, this scene doesn't earn a moving camera
        budget = max(2, MAX_EXPR_PIECES // max(1, len(plan["scenes"])))
        if len(collapsed) > budget:
            step = len(collapsed) / budget
            collapsed = [collapsed[int(i * step)] for i in range(budget)]
        if len(collapsed) <= 1:
            pieces.append((rel_s, rel_e, str(collapsed[0][1] if collapsed
                                             else px(0.5))))
            continue
        for (ta, xa), (tb, xb) in zip(collapsed, collapsed[1:]):
            if tb <= ta:
                continue
            pieces.append((ta, tb,
                           f"({xa}+{xb - xa}*(t-{ta:.2f})/{tb - ta:.2f})"))
        pieces.append((collapsed[-1][0], rel_e, str(collapsed[-1][1])))

    if len(pieces) > MAX_EXPR_PIECES:      # last-resort: one crop per scene
        pieces = []
        for sc in plan["scenes"]:
            cx = sc["cx"] if sc["mode"] == "fixed" else \
                statistics.median(p["cx"] for p in sc["path"])
            pieces.append((sc["start"] - t0, sc["end"] - t0, str(px(cx))))

    expr = str(int((src_w - crop_w) / 2))
    for s, e, x in reversed(pieces):
        expr = f"if(between(t,{s:.2f},{e:.2f}),{x},{expr})"
    return expr


if __name__ == "__main__":
    vp, a, b = sys.argv[1], float(sys.argv[2]), float(sys.argv[3])
    p = crop_plan(vp, a, b)
    dest = WORK_DIR / Path(vp).stem / f"crop_{a:.0f}_{b:.0f}.json"
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(json.dumps(p, indent=1))
    print(json.dumps({"scenes": len(p["scenes"]),
                      "modes": [(s["mode"], s.get("no_face", False))
                                for s in p["scenes"]]}, indent=1))
