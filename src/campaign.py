"""Campaign packaging: captions, posting schedule, and submission sheets.

The publish step needs a rented audited TikTok client (see src/publish.py);
the submit step has no API on any clipping platform and stays manual. What
this module does is make the manual part mechanical: every clip gets the
exact strings to paste, in the order the dashboard asks for them, plus a
ledger row that tracks it from rendered to paid."""
import json
import re
import shutil
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .captions import fit_text
from .config import WORK_DIR

CAIRO = timezone(timedelta(hours=3))          # EEST, Aug 2026

# Where the two largest studies actually agree: Tue-Thu, 2-8pm target-local.
# Cairo = US Eastern +7, Cairo = UK +2.
US_WINDOW_CAIRO = [21, 22, 23]                 # 2-4pm ET
UK_WINDOW_CAIRO = [17, 18, 19, 20]             # 3-6pm UK
BEST_DAYS = (1, 2, 3)                          # Tue, Wed, Thu (Mon=0)
MAX_PER_DAY = 3                                # stay under spam filters

CAMPAIGN = {
    "name": "Frida / Chelsea Hirschhorn",
    "manager": "Clipping Culture",
    "rate_per_1k": 2.50,
    "mention": "@fridamom",
    "must_say": "Chelsea Hirschhorn, CEO and Founder of Frida",
    "platform": "TikTok",
    "hashtags": {
        "default":   ["#fridamom", "#momtok", "#postpartum"],
        "business":  ["#fridamom", "#womeninbusiness", "#femalefounder"],
        "parenting": ["#fridamom", "#momtok", "#newmom"],
        "advertising": ["#fridamom", "#womeninbusiness", "#marketing"],
    },
}


def topic_for(hook: str) -> str:
    """Pick the hashtag set. Word boundaries matter: a naive 'ad' substring
    matches 'admit' and mislabels a motherhood clip as advertising."""
    if re.search(r"\b(ads?|advert\w*|billboard\w*|oscars?|campaign)\b", hook, re.I):
        return "advertising"
    if re.search(r"\b(boss|founder|found|strategy|data|FDA|business|CEO)\b",
                 hook, re.I):
        return "business"
    return "parenting"


def caption_for(hook: str, topic: str = "default") -> str:
    """Campaign template: punchy claim, required attribution, one question,
    three tags. Short by client instruction, emoji allowed for this audience."""
    tags = " ".join(CAMPAIGN["hashtags"].get(topic, CAMPAIGN["hashtags"]["default"]))
    line = hook.rstrip(".!?")
    return (f"{line} 👀 Chelsea Hirschhorn, CEO and Founder of Frida "
            f"{CAMPAIGN['mention']} Do you agree?\n\n{tags}")


def schedule_slots(n: int, start: datetime, audience: str = "us") -> list[datetime]:
    """n posting times inside the target-audience window, Cairo clock."""
    hours = US_WINDOW_CAIRO if audience == "us" else UK_WINDOW_CAIRO
    slots, day, per_day = [], start, 0
    while len(slots) < n:
        if day.weekday() in BEST_DAYS:
            for h in hours:
                if len(slots) >= n or per_day >= MAX_PER_DAY:
                    break
                t = day.replace(hour=h, minute=0, second=0, microsecond=0)
                if t > start:
                    slots.append(t)
                    per_day += 1
        day += timedelta(days=1)
        per_day = 0
    return slots


def package(work_name: str, clips_dir: Path, audience: str = "us",
            start: datetime | None = None) -> list[dict]:
    work = WORK_DIR / work_name
    report = json.loads((work / "batch_report.json").read_text(encoding="utf-8"))
    scores = {s["index"]: s for s in
              json.loads((work / "scores.json").read_text(encoding="utf-8"))}
    rendered = [r for r in report if not r.get("skipped")]
    rendered.sort(key=lambda r: -(scores.get(r["index"], {}).get("pv", 0)))

    start = start or datetime.now(CAIRO)
    slots = schedule_slots(len(rendered), start, audience)
    ledger = []

    for rank, (r, when) in enumerate(zip(rendered, slots), 1):
        sc = scores.get(r["index"], {})
        hook = r["hook"]
        topic = topic_for(hook)
        cap = caption_for(hook, topic)

        folder = clips_dir / f"{rank:02d}_{re.sub(r'[^A-Za-z0-9]+','_',hook)[:44].strip('_')}"
        folder.mkdir(parents=True, exist_ok=True)
        src = Path(r["clip"])
        if src.exists():
            shutil.move(str(src), folder / src.name)
        video = folder / src.name

        # 1. the caption, paste-ready and nothing else
        (folder / "POST.txt").write_text(cap + "\n", encoding="utf-8")

        # 2. the three fields the campaign dashboard asks for
        (folder / "SUBMIT.txt").write_text(
            f"LINK\n(paste your live TikTok URL here after posting)\n\n"
            f"TITLE\n{hook}\n\n"
            f"ANALYTICS\nviews: ____   likes: ____   engagement: ____%\n"
            f"(campaign floor is 0.20%, i.e. 2 likes per 1,000 views)\n",
            encoding="utf-8")

        (folder / "WHEN.txt").write_text(
            f"{when:%A %d %B, %H:%M} Cairo\n"
            f"({'US Eastern ' + (when - timedelta(hours=7)).strftime('%H:%M') if audience=='us' else 'UK ' + (when - timedelta(hours=2)).strftime('%H:%M')} local)\n",
            encoding="utf-8")

        ledger.append({
            "rank": rank, "index": r["index"], "hook": hook,
            "pv": sc.get("pv"), "seconds": r["seconds"],
            "face_pct": r["verify"]["face_coverage_pct"],
            "video": str(video), "folder": str(folder),
            "caption": cap, "scheduled_cairo": when.isoformat(),
            "posted_url": "", "submitted": False,
            "views": None, "likes": None, "earned_usd": None,
        })
        print(f"  {rank:02d}  P(v) {sc.get('pv', 0):>5.1f}%  "
              f"{when:%a %d %b %H:%M}  {hook[:44]}")

    (clips_dir / "LEDGER.json").write_text(
        json.dumps(ledger, ensure_ascii=False, indent=1), encoding="utf-8")
    est = sum(1 for _ in ledger)
    print(f"\n{est} clips scheduled. Ledger -> {clips_dir / 'LEDGER.json'}")
    print(f"Break-even reminder: at ${CAMPAIGN['rate_per_1k']}/1k, "
          f"$100 needs {100/CAMPAIGN['rate_per_1k']*1000:,.0f} views.")
    return ledger


if __name__ == "__main__":
    package(sys.argv[1], Path(sys.argv[2]),
            audience=sys.argv[3] if len(sys.argv) > 3 else "us")
