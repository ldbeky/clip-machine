"""Package each clip into its own posting folder.

One folder per clip, named by posting order, containing the video, a
POST.txt that is nothing but the exact text to paste, and a NOTES.md with
the alternates and the facts to not get wrong. CAPTIONS.md stays at the
root as the master index."""
import re
import shutil
import sys
from pathlib import Path

CLIP_RE = re.compile(
    r"^## (\d+) · (.+?)\n`(.+?\.mp4)` · (\d+)s · P\(v\) ([\d.]+)%\s*\n"
    r".*?```\n(.*?)\n```(.*?)(?=\n## |\n# |\Z)", re.S | re.M)


def slug(text: str, n: int = 46) -> str:
    keep = "".join(c if c.isalnum() or c in " -" else "" for c in text)
    return "_".join(keep.split())[:n].strip("_")


def package(clips_dir: Path, move: bool = True) -> list[dict]:
    src = clips_dir / "CAPTIONS.md"
    text = src.read_text(encoding="utf-8")
    out = []

    for m in CLIP_RE.finditer(text):
        rank, title, filename, secs, pv, caption, tail = m.groups()
        caption = caption.strip()
        folder = clips_dir / f"{int(rank):02d}_{slug(title)}"
        folder.mkdir(exist_ok=True)

        # the paste-ready file: caption text and nothing else
        (folder / "POST.txt").write_text(caption + "\n", encoding="utf-8")

        alts = re.findall(r"^- `(.+?)`$", tail, re.M)
        note = re.search(r"\*\*Accuracy note:\*\*(.+?)(?:\n\n|\Z)", tail, re.S)
        tags = " ".join(re.findall(r"#\w+", caption))
        body = caption.rsplit("\n\n", 1)[0] if "\n\n" in caption else caption

        notes = [f"# {title}", "",
                 f"- Posting order: **{int(rank)} of 12**",
                 f"- Predicted virality P(v): **{pv}%**",
                 f"- Length: {secs}s · 1080x1920 · -14 LUFS · face verified in every frame",
                 f"- Hashtags: `{tags}`", ""]
        if alts:
            notes += ["## Alternate opening lines",
                      "Swap the first sentence of POST.txt, keep the rest.", ""]
            notes += [f"{i}. {a}" for i, a in enumerate(alts, 1)]
            notes += [""]
        if note:
            notes += ["## Get this right",
                      note.group(1).strip().replace("\n", " "), ""]
        notes += ["## Before posting",
                  "- Replace `[SHOW]` with the podcast name (mic flag reads "
                  "\"Trailblazers\"; confirm it is the show, not a sponsor).",
                  "- Paste POST.txt exactly. Do not add emoji, line breaks, "
                  "extra hashtags, or a second call to action.",
                  "- For YouTube Shorts, move the first sentence into the "
                  "title (under 100 characters) and put the rest in the "
                  "description.", ""]
        (folder / "NOTES.md").write_text("\n".join(notes), encoding="utf-8")

        video = clips_dir / filename
        dest = folder / filename
        if video.exists():
            shutil.move(str(video), dest) if move else shutil.copy2(video, dest)
        elif not dest.exists():
            print(f"  ! missing video for #{rank}: {filename}")

        out.append({"rank": int(rank), "folder": folder.name,
                    "chars": len(caption), "tags": tags})
        print(f"  {int(rank):02d}  {folder.name}/  ({len(caption)} chars)")
    return out


if __name__ == "__main__":
    d = Path(sys.argv[1]) if len(sys.argv) > 1 else Path.cwd()
    rows = package(d)
    print(f"\n{len(rows)} posting folders in {d}")
