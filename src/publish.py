"""Publish to TikTok through a RENTED audited client.

Why it works this way: TikTok will not grant Direct Post access to a solo
operator ("Apps must not be for private or personal use"), and self-hosting
does not help because the audit attaches to whoever runs the API client. So
we post through a vendor that already holds the audit.

Two adapters, both read their key from .env:
  UPLOAD_POST_API_KEY   Upload-Post, $24/mo, accepts a direct file upload
  PUBLER_API_KEY + PUBLER_WORKSPACE_ID   Publer Business, $10/mo

Nothing here browser-automates TikTok. That path silently caps fresh
accounts at zero views, which for a per-view payout is worse than a ban.

Dry-run by default: it prints what it WOULD send. Pass --live to send."""
import json
import os
import sys
from pathlib import Path

import requests
from dotenv import load_dotenv

from .config import ROOT

load_dotenv(ROOT / ".env")

UPLOAD_POST_URL = "https://api.upload-post.com/api/upload"
PUBLER_URL = "https://app.publer.com/api/v1/posts/schedule"
BUFFER_URL = "https://api.buffer.com/graphql"

# --- the FREE path -----------------------------------------------------
# Buffer's free plan includes API access (1 key, 250 req/24h, 3000/30d),
# 3 channels, and 10 queued posts per channel. Buffer holds the audited
# TikTok client, so no TikTok developer app is needed. Media must be a
# public URL: src/host.py puts clips on GitHub Releases for free.
BUFFER_CREATE = """
mutation CreatePost($input: CreatePostInput!) {
  createPost(input: $input) { id status scheduledAt }
}
"""


def via_buffer(public_url: str, caption: str, channel_id: str,
               when_iso: str, live: bool = False) -> dict:
    key = os.environ.get("BUFFER_ACCESS_TOKEN")
    variables = {"input": {
        "channelIds": [channel_id],
        "text": caption,
        "schedulingType": "automatic",        # NOT "notification"
        "scheduledAt": when_iso,
        "assets": [{"url": public_url, "type": "video"}],
        "metadata": {"tiktok": {"isAiGenerated": False}},
    }}
    if not live or not key:
        return {"dry_run": True, "endpoint": BUFFER_URL,
                "variables": variables,
                "note": "set BUFFER_ACCESS_TOKEN + BUFFER_CHANNEL_ID, pass --live"}
    r = requests.post(BUFFER_URL, timeout=120,
                      headers={"Authorization": f"Bearer {key}",
                               "Content-Type": "application/json"},
                      json={"query": BUFFER_CREATE, "variables": variables})
    try:
        data = r.json()
    except ValueError:
        return {"error": r.text[:400], "status": r.status_code}
    if data.get("errors"):
        return {"error": data["errors"]}
    return data


def via_upload_post(video: Path, caption: str, profile: str,
                    when_iso: str | None = None, live: bool = False) -> dict:
    key = os.environ.get("UPLOAD_POST_API_KEY")
    payload = {
        "platform[]": "tiktok",
        "user": profile,
        "title": caption,
        "privacy_level": "PUBLIC_TO_EVERYONE",
        "disable_comment": "false",
        "disable_duet": "false",
        "disable_stitch": "false",
    }
    if when_iso:
        payload["scheduled_date"] = when_iso
    if not live or not key:
        return {"dry_run": True, "endpoint": UPLOAD_POST_URL,
                "payload": payload, "file": video.name,
                "note": "set UPLOAD_POST_API_KEY in .env and pass --live"}
    with video.open("rb") as fh:
        r = requests.post(UPLOAD_POST_URL, headers={"Authorization": f"Apikey {key}"},
                          data=payload, files={"video": fh}, timeout=600)
    r.raise_for_status()
    return r.json()


def via_publer(video_url: str, caption: str, when_iso: str,
               live: bool = False) -> dict:
    key = os.environ.get("PUBLER_API_KEY")
    ws = os.environ.get("PUBLER_WORKSPACE_ID")
    body = {"bulk": {"state": "scheduled", "posts": [{
        "networks": {"tiktok": {"type": "video", "media": [{"path": video_url}],
                                "privacy": "public"}},
        "text": caption, "scheduled_at": when_iso}]}}
    if not live or not (key and ws):
        return {"dry_run": True, "endpoint": PUBLER_URL, "body": body,
                "note": "set PUBLER_API_KEY + PUBLER_WORKSPACE_ID and pass --live"}
    r = requests.post(PUBLER_URL, json=body, timeout=120, headers={
        "Authorization": f"Bearer-API {key}", "Publer-Workspace-Id": ws,
        "Content-Type": "application/json"})
    r.raise_for_status()
    return r.json()


def run(ledger_path: str, profile: str = "default", live: bool = False,
        via: str = "buffer"):
    ledger = json.loads(Path(ledger_path).read_text(encoding="utf-8"))
    channel = os.environ.get("BUFFER_CHANNEL_ID", "<BUFFER_CHANNEL_ID>")
    out = []
    for row in ledger:
        if via == "buffer":
            url = row.get("public_url")
            if not url:
                print(f"  ! {row['rank']:02d} not hosted yet, run src.host first")
                continue
            res = via_buffer(url, row["caption"], channel,
                             row["scheduled_cairo"], live=live)
        else:
            res = via_upload_post(Path(row["video"]), row["caption"], profile,
                                  row["scheduled_cairo"], live=live)
        state = "SENT" if live and not res.get("dry_run") else "DRY-RUN"
        print(f"  [{state}] {row['rank']:02d} {row['hook'][:44]} "
              f"-> {row['scheduled_cairo'][:16]}")
        out.append({**row, "publish_result": res})
    if live:
        Path(ledger_path).write_text(json.dumps(out, ensure_ascii=False, indent=1),
                                     encoding="utf-8")
    print("\nAfter each post goes live: copy its URL into the clip's "
          "SUBMIT.txt, then paste into the campaign dashboard.\n"
          "Submit IMMEDIATELY: several platforms count views only from "
          "submission time, not publish time.")
    return out


if __name__ == "__main__":
    run(sys.argv[1],
        profile=sys.argv[2] if len(sys.argv) > 2 else "default",
        via="upload-post" if "--upload-post" in sys.argv else "buffer",
        live="--live" in sys.argv)
