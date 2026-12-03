"""Stage 7: karaoke captions as ASS, Arabic-safe.
Technique per research: one Dialogue event per word-interval carrying the
FULL cue text with inline color overrides at word boundaries only (never
mid-word \\k tags, which break Arabic letter joining). Hook headline is a
separate top-anchored layer present from frame one."""
import re
import sys
from pathlib import Path

from .config import (CAPTION_FONT_AR, CAPTION_FONT_EN, CAPTION_FONT_SIZE,
                     CAPTION_OUTLINE, CAPTION_Y_TOP, HIGHLIGHT_COLOR_ASS,
                     HOOK_Y, MAX_CHARS_PER_CUE, MAX_WORDS_PER_CUE,
                     PRIMARY_COLOR_ASS, SAFE_X0, SAFE_X1)

AR_RE = re.compile(r"[؀-ۿ]")

FONT_FILES = {
    # a Black (900) static instance built from the variable font; the
    # variable file itself resolves to Thin in fontconfig, so libass
    # renders it far too light for captions
    "MontserratClip": [Path.home() / "Library/Fonts/Montserrat-Black.ttf"],
    "Geeza Pro": [Path("/System/Library/Fonts/Supplemental/GeezaPro.ttc"),
                  Path("/Library/Fonts/GeezaPro.ttc")],
}
FIT_SAFETY = 0.94        # libass metrics differ slightly from PIL


def _pil_font(family: str, size: int):
    from PIL import ImageFont

    for p in FONT_FILES.get(family, []):
        if p.exists():
            try:
                f = ImageFont.truetype(str(p), size)
                try:                     # variable fonts: pick a bold axis
                    f.set_variation_by_axes([700])
                except Exception:        # noqa: BLE001 - static font, fine
                    pass
                return f
            except Exception:            # noqa: BLE001
                continue
    return None


def _text_width(text: str, family: str, size: int) -> float:
    f = _pil_font(family, size)
    if f is None:                        # fall back to an estimate
        return len(text) * size * 0.58
    return f.getbbox(text)[2] - f.getbbox(text)[0]


def fit_text(text: str, family: str, size: int, max_w: int,
             max_lines: int = 2, min_size: int = 40) -> tuple[str, int]:
    """Wrap and, if needed, shrink text so it always fits inside max_w.
    Returns (text with \\N breaks, font size actually used)."""
    budget = max_w * FIT_SAFETY
    words = text.split()
    while size >= min_size:
        lines, cur = [], ""
        overflow = False
        for w in words:
            trial = f"{cur} {w}".strip()
            if _text_width(trial, family, size) <= budget or not cur:
                cur = trial
                if not cur or _text_width(cur, family, size) > budget:
                    overflow = True      # a single word too wide for the box
            else:
                lines.append(cur)
                cur = w
        if cur:
            lines.append(cur)
        if len(lines) <= max_lines and not overflow:
            return "\\N".join(lines), size
        size -= 4
    return "\\N".join(lines[:max_lines]), max(size, min_size)


def is_arabic(text: str) -> bool:
    return bool(AR_RE.search(text))


def _fmt_t(s: float) -> str:
    h = int(s // 3600)
    m = int(s % 3600 // 60)
    sec = s % 60
    return f"{h}:{m:02d}:{sec:05.2f}"


def group_cues(words: list[dict], font: str = CAPTION_FONT_EN,
               size: int = CAPTION_FONT_SIZE,
               max_w: int = SAFE_X1 - SAFE_X0) -> list[list[dict]]:
    """Group word dicts {w, s, e} into short cues that always fit the safe
    width. Width is measured, not guessed from character counts, because a
    cue that overflows gets clipped by the frame edge."""
    budget = max_w * FIT_SAFETY
    cues, cur = [], []
    for w in words:
        gap = cur and (w["s"] - cur[-1]["e"]) > 0.6
        trial = " ".join(x["w"] for x in cur + [w])
        too_wide = bool(cur) and _text_width(trial, font, size) > budget
        too_many = len(cur) >= MAX_WORDS_PER_CUE
        too_long = bool(cur) and len(trial) > MAX_CHARS_PER_CUE
        if gap or too_wide or too_many or too_long:
            cues.append(cur)
            cur = []
        cur.append(w)
    if cur:
        cues.append(cur)
    return cues


def build_ass(words: list[dict], clip_start: float, hook: str | None = None,
              clip_len: float | None = None) -> str:
    """words: word dicts covering the clip, timestamps in SOURCE time.
    Returns full ASS text with times rebased to clip time."""
    sample = " ".join(w["w"] for w in words[:20])
    font = CAPTION_FONT_AR if is_arabic(sample) else CAPTION_FONT_EN

    max_w = SAFE_X1 - SAFE_X0
    hook_size = int(CAPTION_FONT_SIZE * 0.82)
    hook_fitted = None
    if hook:
        hook_fitted, hook_size = fit_text(hook, font, hook_size, max_w,
                                          max_lines=2)

    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: 1080
PlayResY: 1920
WrapStyle: 0

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Caption,{font},{CAPTION_FONT_SIZE},{PRIMARY_COLOR_ASS},{HIGHLIGHT_COLOR_ASS},&H00000000,&H7F000000,-1,0,0,0,100,100,0,0,1,{CAPTION_OUTLINE},1,8,90,90,{CAPTION_Y_TOP},1
Style: Hook,{font},{hook_size},{PRIMARY_COLOR_ASS},{PRIMARY_COLOR_ASS},&H00000000,&H90000000,-1,0,0,0,100,100,0,0,3,{CAPTION_OUTLINE - 2},0,8,{SAFE_X0},{SAFE_X0},{HOOK_Y},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    events = []
    if hook_fitted and clip_len:
        events.append(
            f"Dialogue: 2,{_fmt_t(0)},{_fmt_t(min(clip_len, 4.0))},Hook,,0,0,0,,"
            f"{{\\fad(0,180)}}{hook_fitted}")

    for cue in group_cues(words, font, CAPTION_FONT_SIZE, max_w):
        n = len(cue)
        for i, w in enumerate(cue):
            s = w["s"] - clip_start
            e = (cue[i + 1]["s"] if i + 1 < n else cue[-1]["e"]) - clip_start
            if e <= s:
                e = s + 0.08
            parts = []
            for j, wj in enumerate(cue):
                color = HIGHLIGHT_COLOR_ASS if j == i else PRIMARY_COLOR_ASS
                parts.append(f"{{\\c{color}}}{wj['w']}")
            text = " ".join(parts)
            events.append(
                f"Dialogue: 0,{_fmt_t(max(s, 0))},{_fmt_t(e)},Caption,,0,0,0,,"
                f"{text}")
    return header + "\n".join(events) + "\n"


def write_ass(words: list[dict], clip_start: float, dest: Path,
              hook: str | None = None, clip_len: float | None = None) -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(build_ass(words, clip_start, hook, clip_len),
                    encoding="utf-8")
    return dest


if __name__ == "__main__":
    import json
    tr = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    a, b = float(sys.argv[2]), float(sys.argv[3])
    words = [w for seg in tr["segments"] for w in seg["words"]
             if a <= w["s"] < b]
    out = Path(sys.argv[4])
    write_ass(words, a, out, hook=sys.argv[5] if len(sys.argv) > 5 else None,
              clip_len=b - a)
    print(f"ass: {out} ({len(words)} words)")
