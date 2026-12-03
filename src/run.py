"""End-to-end runner: long-form video in, verified clips out.

    python -m src.run "/path/video.mp4" [--model small] [--music music/bed.mp3]

Stages: transcribe -> Gemini candidates -> face-coverage rank ->
face-aware segment build (speaker-locked crop, silence pruned) ->
karaoke captions + hook -> render -> verify. A clip that fails the face
rule is reported, never silently shipped."""
import argparse
import json
import sys
from pathlib import Path

from .captions import write_ass
from .config import WORK_DIR
from .detect import find_candidates
from .multicut import remap_words, render_segments
from .segments import build_segments, rank_candidates
from .transcribe import transcribe
from .verify import verify_clip

MIN_COVERAGE_TO_TRY = 85.0      # below this the camera can't carry the moment


def slug(text: str, n: int = 40) -> str:
    keep = "".join(c if c.isalnum() or c in " -_" else "" for c in text)
    return "_".join(keep.split())[:n] or "clip"


def run(video: str, model: str = "small", music: str | None = None,
        top_n: int = 3, language: str | None = None) -> list[dict]:
    video = str(Path(video).expanduser())
    work = WORK_DIR / Path(video).stem
    tr_path = work / "transcript.json"
    cand_path = work / "candidates.json"

    if not tr_path.exists():
        transcribe(video, model_size=model, language=language)
    transcript = json.loads(tr_path.read_text(encoding="utf-8"))

    if not cand_path.exists():
        find_candidates(str(tr_path))

    print("\n[rank] scanning candidates for face coverage")
    ranked = rank_candidates(video, str(tr_path), str(cand_path))

    results = []
    for cand in ranked[:top_n]:
        if cand["face_coverage_pct"] < MIN_COVERAGE_TO_TRY:
            print(f"[skip] {cand['hook_line'][:50]} "
                  f"(face {cand['face_coverage_pct']}%)")
            continue
        span = (cand["start"], cand["end"])
        built = build_segments(video, transcript, span)
        segs = built["segments"]
        if not segs:
            print(f"[skip] no face-covered speech in {span}")
            continue
        total = sum(b - a for a, b in segs)
        name = f"{int(cand['start'])}_{slug(cand['hook_line'])}"
        words = remap_words(transcript, segs)
        ass = work / f"{name}.ass"
        write_ass(words, 0.0, ass, hook=cand["hook_line"][:60],
                  clip_len=total)
        out = render_segments(video, segs, name, ass_path=str(ass),
                              music_path=music)
        v = verify_clip(str(out))
        print(f"[{'PASS' if v['pass'] else 'FAIL'}] {name}: "
              f"{v['face_coverage_pct']}% face, {total:.1f}s")
        results.append({"clip": str(out), "seconds": round(total, 2),
                        "hook": cand["hook_line"], "verify": v,
                        "segments": segs})

    report = work / "run_report.json"
    report.write_text(json.dumps(results, ensure_ascii=False, indent=1),
                      encoding="utf-8")
    print(f"\nreport -> {report}")
    return results


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("video")
    ap.add_argument("--model", default="small")
    ap.add_argument("--music", default=None)
    ap.add_argument("--top", type=int, default=3)
    ap.add_argument("--language", default=None)
    a = ap.parse_args()
    run(a.video, model=a.model, music=a.music, top_n=a.top,
        language=a.language)
