"""Face-aware segment building.

The hard rule is a full face on screen at every instant, preferably the
speaker's. Program feeds break that with cutaways: the director cuts to the
listener, often in profile, while the guest keeps talking. So segments are
not chosen from the transcript alone. The source is scanned for face
presence, contiguous good-face RUNS are extracted, and speech segments are
intersected with those runs. Anything the camera can't cover with a face is
not shipped."""
import json
import sys
from pathlib import Path

import cv2

from .config import WORK_DIR
from .multicut import prune_silences
from .reframe import _face_detector, detect_faces_frame

SCAN_FPS = 4.0
BRIDGE_GAP = 0.6        # ignore dropouts shorter than this inside a run
MIN_RUN = 1.4           # a usable run of face-covered video
MIN_SEG = 1.2           # don't ship sub-1.2s shards
MIN_FACE_W = 0.055      # a face this small reads as an empty wide shot


def scan_faces(video_path: str, t0: float, t1: float,
               fps: float = SCAN_FPS) -> list[dict]:
    """[{t, ok, faces}] across a span. ok = a usably large face is present."""
    cap = cv2.VideoCapture(str(video_path))
    det = _face_detector()
    out, step, t = [], 1.0 / fps, t0
    while t < t1:
        cap.set(cv2.CAP_PROP_POS_MSEC, t * 1000)
        ok, frame = cap.read()
        if not ok:
            break
        faces = detect_faces_frame(det, frame)
        big = [f for f in faces if f["w"] >= MIN_FACE_W]
        out.append({"t": round(t, 3), "ok": bool(big), "faces": big})
        t += step
    cap.release()
    det.close()
    return out


def good_runs(scan: list[dict], fps: float = SCAN_FPS) -> list[tuple[float, float]]:
    """Contiguous spans where a face is present, bridging brief dropouts."""
    step = 1.0 / fps
    runs: list[list[float]] = []
    for s in scan:
        if not s["ok"]:
            continue
        if runs and s["t"] - runs[-1][1] <= BRIDGE_GAP:
            runs[-1][1] = s["t"] + step
        else:
            runs.append([s["t"], s["t"] + step])
    return [(a, b) for a, b in runs if b - a >= MIN_RUN]


def _word_gaps(transcript: dict, t0: float, t1: float) -> list[float]:
    """Midpoints of inter-word gaps: the least audible places to cut."""
    words = sorted((w for seg in transcript["segments"] for w in seg["words"]
                    if t0 - 2 <= w["s"] <= t1 + 2), key=lambda w: w["s"])
    return [(a["e"] + b["s"]) / 2 for a, b in zip(words, words[1:])
            if b["s"] - a["e"] > 0.06]


def _snap(t: float, gaps: list[float], window: float = 0.45) -> float:
    near = [g for g in gaps if abs(g - t) <= window]
    return min(near, key=lambda g: abs(g - t)) if near else t


def scan_faces_in_crop(video_path: str, t0: float, t1: float,
                       fps: float = SCAN_FPS) -> tuple[list[dict], dict]:
    """Face presence measured INSIDE the crop window the renderer will use.
    A face elsewhere in the source frame does not count: the viewer only
    sees the crop, so that is where the rule must hold."""
    from .reframe import crop_center_at, crop_plan

    plan = crop_plan(video_path, t0, t1)
    crop_frac = plan["crop_w"] / plan["src_w"]
    half = crop_frac / 2
    scan = scan_faces(video_path, t0, t1, fps=fps)
    for s in scan:
        cx = crop_center_at(plan, s["t"])
        inside = []
        for f in s["faces"]:
            # the WHOLE face must sit inside the window, not just its center
            if (f["cx"] - f["w"] / 2 > cx - half + 0.005 and
                    f["cx"] + f["w"] / 2 < cx + half - 0.005):
                inside.append(f)
        s["ok"] = bool(inside)
        s["faces"] = inside
    return scan, plan


def build_segments(video_path: str, transcript: dict,
                   span: tuple[float, float]) -> dict:
    """Intersect speech (silence-pruned) with face-covered runs, snapping
    cut points to word gaps. Returns segments + a coverage report."""
    t0, t1 = span
    scan, _plan = scan_faces_in_crop(video_path, t0, t1)
    runs = [(a, min(b, t1)) for a, b in good_runs(scan)]   # clamp to the span
    covered = sum(b - a for a, b in runs)
    speech = prune_silences(transcript, span)
    gaps = _word_gaps(transcript, t0, t1)

    segs: list[tuple[float, float]] = []
    for (s0, s1) in speech:
        for (r0, r1) in runs:
            a, b = max(s0, r0), min(s1, r1)
            if b - a < MIN_SEG:
                continue
            a2 = _snap(a, gaps) if a > s0 + 0.05 else a
            b2 = _snap(b, gaps) if b < s1 - 0.05 else b
            if b2 - a2 >= MIN_SEG:
                segs.append((round(a2, 3), round(b2, 3)))
    segs.sort()
    merged: list[list[float]] = []
    for s, e in segs:
        if merged and s - merged[-1][1] < 0.2:
            merged[-1][1] = e
        else:
            merged.append([s, e])
    segs = [(a, b) for a, b in merged]

    total = sum(b - a for a, b in segs)
    return {"span": [t0, t1],
            "face_coverage_pct": round(100 * covered / max(t1 - t0, 0.01), 1),
            "runs": runs, "segments": segs,
            "clip_seconds": round(total, 2), "cuts": max(0, len(segs) - 1)}


def rank_candidates(video_path: str, transcript_path: str,
                    candidates_path: str, scan_fps: float = 2.0) -> list[dict]:
    """Cheap first pass: score every candidate by face coverage so the
    expensive work only runs on moments the camera can actually carry."""
    tr = json.loads(Path(transcript_path).read_text(encoding="utf-8"))
    cands = json.loads(Path(candidates_path).read_text(encoding="utf-8"))["candidates"]
    out = []
    for i, c in enumerate(cands):
        scan = scan_faces(video_path, c["start"], c["end"], fps=scan_fps)
        ok = sum(1 for s in scan if s["ok"])
        pct = round(100 * ok / max(len(scan), 1), 1)
        out.append({**c, "index": i, "face_coverage_pct": pct})
        print(f"  [{i:2d}] {c['start']:6.0f}-{c['end']:<6.0f} "
              f"face {pct:5.1f}%  {c['hook_line'][:58]}")
    out.sort(key=lambda c: -c["face_coverage_pct"])
    return out


if __name__ == "__main__":
    video, tr_path, cand_path = sys.argv[1], sys.argv[2], sys.argv[3]
    ranked = rank_candidates(video, tr_path, cand_path)
    dest = Path(tr_path).parent / "ranked.json"
    dest.write_text(json.dumps(ranked, ensure_ascii=False, indent=1),
                    encoding="utf-8")
    print(f"\nranked -> {dest}")
