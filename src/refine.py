"""Editorial refinement of raw candidates.

Raw detection reliably fails two ways: it ends before the payoff (the
sample's best clip had its punchline outside the proposed span), and it
keeps digressions that push the clip past the length where completion
collapses. So each candidate is re-cut against a WIDER transcript window
into a small set of keep-spans forming one complete arc."""
import json
import os
import sys
import time
from pathlib import Path

from dotenv import load_dotenv

from .config import ROOT

load_dotenv(ROOT / ".env")

LOOK_BACK = 60.0
LOOK_FWD = 120.0
MODEL_CHAIN = ("gemini-2.5-flash", "gemini-flash-latest",
               "gemini-2.5-flash-lite")

SCHEMA = {
    "type": "object",
    "properties": {
        "usable": {"type": "boolean"},
        "reject_reason": {"type": "string"},
        "hook_headline": {"type": "string"},
        "arc": {"type": "string"},
        "payoff_line": {"type": "string"},
        "keep_spans": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"start": {"type": "number"},
                               "end": {"type": "number"},
                               "role": {"type": "string"}},
                "required": ["start", "end", "role"],
            },
        },
    },
    "required": ["usable", "hook_headline", "keep_spans", "arc"],
}

PROMPT = """You are a senior short-form editor cutting a podcast clip.

Below is a timestamped transcript WINDOW. A moment of interest was flagged
around {start:.0f}s-{end:.0f}s, but those boundaries are only a hint: they
are often wrong, usually by ending before the payoff lands.

Produce the strongest standalone vertical clip from this window.

HARD RULES:
- Return 1-4 keep_spans (seconds, source time). They are concatenated in
  order, so they must read as one continuous thought.
- TOTAL length across spans must be 25-55 seconds. This is the single most
  important constraint: longer clips lose the viewer.
- The FIRST span must open on a line that works cold, with no prior
  context. Never open mid-setup on a dangling pronoun.
- The LAST span must contain the payoff: the punchline, the reveal, the
  number, or the lesson. A clip that stops before its payoff is worthless.
- Cut the middle hard. Drop digressions, restarts, "I mean", tangents, and
  any sentence that does not serve the arc. That is what the middle spans
  are for.
- Snap boundaries to sentence starts and ends.
- Do NOT invent time ranges outside the window below.

Set usable=false if the window contains no complete arc worth clipping
(pure chit-chat, an unresolved fragment, or a thought that needs context
you cannot include).

hook_headline: max 8 words, a scroll-stopping line for the top of the
screen. Prefer a verbatim quote from the payoff, or a curiosity gap it
creates. Never a spoiler of the punchline itself.
arc: one sentence on how it opens, turns, and pays off.
payoff_line: quote the exact sentence that pays it off.

TRANSCRIPT WINDOW:
{window}
"""


def window_text(tr: dict, t0: float, t1: float) -> str:
    return "\n".join(f"[{s['start']:.1f}-{s['end']:.1f}] {s['text']}"
                     for s in tr["segments"] if t0 <= s["start"] <= t1)


def refine_one(client, cfg, tr: dict, cand: dict) -> dict | None:
    from google.genai import types

    t0 = max(0.0, cand["start"] - LOOK_BACK)
    t1 = cand["end"] + LOOK_FWD
    body = PROMPT.format(start=cand["start"], end=cand["end"],
                         window=window_text(tr, t0, t1))
    for m in MODEL_CHAIN:
        for i in range(3):
            try:
                r = client.models.generate_content(model=m, contents=body,
                                                   config=cfg)
                return json.loads(r.text)
            except Exception as exc:                    # noqa: BLE001
                if any(k in str(exc) for k in ("503", "429", "UNAVAILABLE")):
                    time.sleep(4 * (i + 1))
                    continue
                print(f"  [refine] {m} error: {str(exc)[:90]}")
                break
    return None


def refine_all(transcript_path: str, candidates_path: str) -> list[dict]:
    from google import genai
    from google.genai import types

    tr = json.loads(Path(transcript_path).read_text(encoding="utf-8"))
    cands = json.loads(Path(candidates_path).read_text(encoding="utf-8"))["candidates"]
    client = genai.Client(api_key=os.environ["GEMINI_API_KEY"])
    cfg = types.GenerateContentConfig(response_mime_type="application/json",
                                      response_schema=SCHEMA, temperature=0.3)
    out = []
    for i, c in enumerate(cands):
        res = refine_one(client, cfg, tr, c)
        if not res:
            print(f"  [{i:2d}] refine failed")
            continue
        if not res.get("usable") or not res.get("keep_spans"):
            print(f"  [{i:2d}] rejected: {res.get('reject_reason','')[:60]}")
            continue
        total = sum(s["end"] - s["start"] for s in res["keep_spans"])
        res["index"] = i
        res["total_seconds"] = round(total, 1)
        out.append(res)
        print(f"  [{i:2d}] {total:5.1f}s  {len(res['keep_spans'])} spans  "
              f"| {res['hook_headline'][:52]}")
    dest = Path(transcript_path).parent / "refined.json"
    dest.write_text(json.dumps(out, ensure_ascii=False, indent=1),
                    encoding="utf-8")
    print(f"\nrefined -> {dest} ({len(out)} usable of {len(cands)})")
    return out


if __name__ == "__main__":
    refine_all(sys.argv[1], sys.argv[2])
