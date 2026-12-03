"""Free public hosting for rendered clips, via GitHub Releases.

Schedulers that publish to TikTok on your behalf (Buffer, Metricool) accept
media only as a public HTTPS URL, never as a file upload. GitHub Releases
gives that for free, with no payment card, no bandwidth bill, and a CLI
that already works on this machine.

Cloudflare R2 was the obvious alternative and was rejected: its free tier
requires a card on file."""
import json
import subprocess
import sys
from pathlib import Path

REPO_NAME = "clip-host"
TAG = "clips"


def ensure_repo(user: str | None = None) -> str:
    """Create (once) a public repo to hold release assets."""
    who = user or subprocess.run(["gh", "api", "user", "--jq", ".login"],
                                 capture_output=True, text=True,
                                 check=True).stdout.strip()
    full = f"{who}/{REPO_NAME}"
    exists = subprocess.run(["gh", "repo", "view", full],
                            capture_output=True, text=True).returncode == 0
    if not exists:
        subprocess.run(["gh", "repo", "create", full, "--public",
                        "--description", "Public hosting for short-form clips"],
                       check=True, capture_output=True)
        print(f"created {full}")
    # GitHub refuses to create a release in an empty repo, so seed one commit
    has_commit = subprocess.run(
        ["gh", "api", f"repos/{full}/commits", "--jq", "length"],
        capture_output=True, text=True).returncode == 0
    if not has_commit:
        import base64
        content = base64.b64encode(b"Public hosting for short-form clips.\n").decode()
        subprocess.run(["gh", "api", f"repos/{full}/contents/README.md",
                        "-X", "PUT", "-f", "message=init",
                        "-f", f"content={content}"],
                       check=True, capture_output=True)

    # a release is just a container for the assets
    r = subprocess.run(["gh", "release", "view", TAG, "--repo", full],
                       capture_output=True, text=True)
    if r.returncode != 0:
        subprocess.run(["gh", "release", "create", TAG, "--repo", full,
                        "--title", "clips", "--notes", "video assets"],
                       check=True, capture_output=True)
    return full


def upload(video: Path, repo: str) -> str:
    """Upload one clip, return its public HTTPS URL."""
    subprocess.run(["gh", "release", "upload", TAG, str(video),
                    "--repo", repo, "--clobber"], check=True,
                   capture_output=True)
    return (f"https://github.com/{repo}/releases/download/{TAG}/"
            f"{video.name.replace(' ', '.')}")


def host_ledger(ledger_path: str) -> list[dict]:
    ledger = json.loads(Path(ledger_path).read_text(encoding="utf-8"))
    repo = ensure_repo()
    for row in ledger:
        v = Path(row["video"])
        if not v.exists():
            print(f"  ! missing {v.name}")
            continue
        row["public_url"] = upload(v, repo)
        print(f"  {row['rank']:02d} -> {row['public_url']}")
    Path(ledger_path).write_text(json.dumps(ledger, ensure_ascii=False,
                                            indent=1), encoding="utf-8")
    return ledger


if __name__ == "__main__":
    host_ledger(sys.argv[1])
