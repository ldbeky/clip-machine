"""Batch-render every refined candidate into a verified clip.

Per clip: face-aware segments -> fitted karaoke captions + hook -> its own
music bed window -> render -> verify. Clips that cannot hold a face or
cannot make length are reported as skipped, never silently shipped."""
import json
import sys
from pathlib import Path

from .captions import write_ass
from .config import WORK_DIR
from .multicut import remap_words, render_segments
from .music import prepare_bed
from .segments import build_segments
from .verify import verify_clip

MIN_CLIP_S = 20.0
MAX_CLIP_S = 75.0
BEDS = ["music/bed_thinker_a.mp3", "music/bed_thinker_b.mp3"]


def slug(text: str, n: int = 44) -> str:
    keep = "".join(c if c.isalnum() or c in " -_" else "" for c in text)
    return "_".join(keep.split())[:n] or "clip"


def overlaps(a: list, b: list) -> bool:
    """Two clips overlap if their source ranges intersect materially."""
    a0, a1 = min(s["start"] for s in a), max(s["end"] for s in a)
    b0, b1 = min(s["start"] for s in b), max(s["end"] for s in b)
    inter = max(0.0, min(a1, b1) - max(a0, b0))
    return inter > 0.5 * min(a1 - a0, b1 - b0)


def run_batch(video: str, work_name: str, start_at: int = 0) -> list[dict]:
    work = WORK_DIR / work_name
    tr = json.loads((work / "transcript.json").read_text(encoding="utf-8"))
    refined = json.loads((work / "refined.json").read_text(encoding="utf-8"))

    # drop near-duplicate cuts of the same moment
    kept: list[dict] = []
    for r in refined:
        if any(overlaps(r["keep_spans"], k["keep_spans"]) for k in kept):
            print(f"[dedupe] skip #{r['index']} {r['hook_headline'][:40]}")
            continue
        kept.append(r)

    out_path = work / "batch_report.json"
    results = json.loads(out_path.read_text()) if out_path.exists() else []
    done = {r["index"] for r in results}

    for n, r in enumerate(kept):
        if r["index"] in done or n < start_at:
            continue
        print(f"\n=== [{r['index']}] {r['hook_headline']}")
        segs = []
        for sp in r["keep_spans"]:
            try:
                b = build_segments(video, tr, (sp["start"], sp["end"]))
            except Exception as exc:                        # noqa: BLE001
                print(f"  segment error: {str(exc)[:80]}")
                continue
            segs += b["segments"]
        segs = sorted(set(segs))
        total = sum(b - a for a, b in segs)
        if total < MIN_CLIP_S:
            print(f"  [skip] only {total:.1f}s survived the face rule")
            results.append({"index": r["index"], "skipped": True,
                            "reason": f"only {total:.1f}s face-covered",
                            "hook": r["hook_headline"]})
            out_path.write_text(json.dumps(results, ensure_ascii=False,
                                           indent=1), encoding="utf-8")
            continue
        while total > MAX_CLIP_S and len(segs) > 1:
            segs.pop()
            total = sum(b - a for a, b in segs)

        name = f"{int(segs[0][0])}_{slug(r['hook_headline'])}"
        words = remap_words(tr, segs)
        ass = work / f"{name}.ass"
        write_ass(words, 0.0, ass, hook=r["hook_headline"], clip_len=total)

        bed_src = BEDS[r["index"] % len(BEDS)]
        try:
            bed = prepare_bed(bed_src, total, work / f"bed_{name}.wav",
                              lift_last=min(10.0, total * 0.2), lift_db=3.0,
                              nth=(r["index"] // len(BEDS)) % 4)
            clip = render_segments(video, segs, name, ass_path=str(ass),
                                   music_path=str(bed))
            v = verify_clip(str(clip))
        except Exception as exc:                            # noqa: BLE001
            print(f"  [error] {str(exc)[:120]}")
            results.append({"index": r["index"], "skipped": True,
                            "reason": f"render error: {str(exc)[:120]}",
                            "hook": r["hook_headline"]})
            out_path.write_text(json.dumps(results, ensure_ascii=False,
                                           indent=1), encoding="utf-8")
            continue
        print(f"  [{'PASS' if v['pass'] else 'FAIL'}] "
              f"{v['face_coverage_pct']}% face over {total:.1f}s")
        results.append({"index": r["index"], "clip": str(clip),
                        "seconds": round(total, 2),
                        "hook": r["hook_headline"], "arc": r.get("arc", ""),
                        "payoff": r.get("payoff_line", ""),
                        "segments": segs, "verify": v, "skipped": False})
        out_path.write_text(json.dumps(results, ensure_ascii=False, indent=1),
                            encoding="utf-8")
    print(f"\nreport -> {out_path}")
    return results


if __name__ == "__main__":
    run_batch(sys.argv[1], sys.argv[2],
              start_at=int(sys.argv[3]) if len(sys.argv) > 3 else 0)
