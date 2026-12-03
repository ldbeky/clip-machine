"""Stage 3: candidate moment detection via Gemini (the eyes, not the judge).
Transcript-first for free-tier economy. Gemini proposes candidates with
timestamps and context; the virality verdict belongs to the skill gate
(viral02 / entropy01 / neuro01), which runs in the Claude session."""
import json
import os
import sys
from pathlib import Path

from dotenv import load_dotenv

from .config import ROOT, WORK_DIR

load_dotenv(ROOT / ".env")

SCHEMA = {
    "type": "object",
    "properties": {
        "candidates": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "start": {"type": "number"},
                    "end": {"type": "number"},
                    "hook_line": {"type": "string"},
                    "moment_type": {"type": "string"},
                    "summary": {"type": "string"},
                    "emotional_peak": {"type": "string"},
                    "self_contained": {"type": "boolean"},
                    "setup_needed_before_start": {"type": "boolean"},
                },
                "required": ["start", "end", "hook_line", "moment_type",
                             "summary", "self_contained"],
            },
        }
    },
    "required": ["candidates"],
}

CAMPAIGN_PROMPT = """You are the moment-scout for a paid clipping campaign.
Below is a timestamped transcript of a long-form interview.

THE CLIENT'S BRIEF, IN THEIR WORDS: "Focus on high-tension moments,
thought-provoking statements, and conversation-driving topics. Prioritize
clips that will spark comments and engagement, not general brand
storytelling."

Find the 10-18 strongest candidate moments for standalone vertical clips.

HUNT FOR: opinions people will argue with, blunt or unguarded statements,
things a CEO is not supposed to say out loud, moments of conflict or
frustration, surprising numbers, taboo or squeamish subjects treated
frankly, and personal stories with a real turn in them.

ACTIVELY REJECT: product explanations, feature lists, brand origin
storytelling with no tension, gratitude and credit-giving, anything that
sounds like marketing copy in the speaker's mouth. A clip that flatters the
brand but starts no conversation is worthless to this campaign.

Rules:
- start/end are seconds in source time, snapped to natural speech boundaries.
- hook_line: the single most scroll-stopping sentence, quoted VERBATIM.
- moment_type: one of story / claim / laugh / conflict / insight / question.
- self_contained: true only if a viewer with zero context understands it.
- setup_needed_before_start: true if the moment depends on an earlier setup.
- Prefer moments whose FIRST sentence already works as a cold open.

TRANSCRIPT:
{transcript}
"""

PROMPT = """You are the moment-scout for a viral clipping pipeline. Below is a
timestamped transcript of a long-form video. Find the 8-15 strongest candidate
moments for standalone vertical clips (20-90 seconds each).

Hunt for: emotional spikes, laughter, controversy, confident bold claims,
complete story arcs, quotable lines, questions that create curiosity gaps,
moments of surprise or conflict. Each candidate must be a COMPLETE thought:
never amputate the setup a punchline needs, never cut before the payoff of a
promise made on screen.

Rules:
- start/end are seconds in source time, snapped to natural speech boundaries.
- hook_line: the single most scroll-stopping sentence, quoted VERBATIM in the
  original language (Arabic stays Arabic).
- moment_type: one of story / claim / laugh / conflict / insight / question.
- self_contained: true only if a viewer with zero context understands it.
- setup_needed_before_start: true if the moment depends on an earlier setup.
- Prefer moments whose FIRST sentence already works as a cold open.

TRANSCRIPT:
{transcript}
"""


def flat_transcript(tr: dict) -> str:
    lines = []
    for seg in tr["segments"]:
        lines.append(f"[{seg['start']:.1f}-{seg['end']:.1f}] {seg['text']}")
    return "\n".join(lines)


MODEL_CHAIN = ("gemini-2.5-flash", "gemini-flash-latest",
               "gemini-2.5-flash-lite", "gemini-2.5-pro")


def find_candidates(transcript_path: str, model: str | None = None,
                    attempts: int = 3, campaign: bool = False) -> dict:
    import time

    from google import genai
    from google.genai import types

    tr = json.loads(Path(transcript_path).read_text(encoding="utf-8"))
    client = genai.Client(api_key=os.environ["GEMINI_API_KEY"])
    chain = (model,) if model else MODEL_CHAIN
    cfg = types.GenerateContentConfig(
        response_mime_type="application/json",
        response_schema=SCHEMA,
        temperature=0.4,
    )
    tmpl = CAMPAIGN_PROMPT if campaign else PROMPT
    body = tmpl.format(transcript=flat_transcript(tr))

    last = None
    for m in chain:
        for i in range(attempts):
            try:
                resp = client.models.generate_content(model=m, contents=body,
                                                      config=cfg)
                data = json.loads(resp.text)
                print(f"[detect] model={m}")
                break
            except Exception as exc:                       # noqa: BLE001
                last = exc
                if "503" in str(exc) or "429" in str(exc) or "UNAVAILABLE" in str(exc):
                    time.sleep(4 * (i + 1))
                    continue
                raise
        else:
            continue
        break
    else:
        raise RuntimeError(f"all models unavailable; last error: {last}")
    dest = Path(transcript_path).parent / "candidates.json"
    dest.write_text(json.dumps(data, ensure_ascii=False, indent=1),
                    encoding="utf-8")
    print(f"candidates: {dest} ({len(data['candidates'])} moments)")
    return data


if __name__ == "__main__":
    find_candidates(sys.argv[1],
                    campaign="--campaign" in sys.argv)
