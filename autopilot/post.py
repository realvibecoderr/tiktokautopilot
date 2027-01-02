"""Post rendered videos to TikTok through the Buffer API.

Usage:
    python -m autopilot.post output/<id>.json [output/<id2>.json ...] [--time 18:00] [--now]
    python -m autopilot.post --stats     # views of every published video
    python -m autopilot.post --waiting   # finished videos that are not in Buffer yet

One post per day (Master's decision, 2026-12-23): each video goes to the next
day (Europe/Berlin) on which nothing was sent or scheduled yet, in the order
given. A video whose caption is already in Buffer is skipped, and videos that
find no free day within --max-days are reported and left out. Accounts with 0
views only get a warning; posting goes on.

Each JSON is the metadata file that autopilot.render writes next to the MP4.
The video is uploaded to Buffer's upload service, then a TikTok post is
created with the caption, the hashtags and the "AI-generated" disclosure.

Story videos (autopilot.story) are invented and do not fit the fact-checked
explainer account, so they are left out unless --story is given.

--now posts today even if the day is taken (still never a video twice). A
--time that has already passed today is posted right away.

The API key comes from BUFFER_API_KEY. In the cloud environment it is stored
as a network secret for api.buffer.com and uploads.buffer.com, so the proxy
adds the real Authorization header and the placeholder below is replaced.
"""
from __future__ import annotations

import argparse
import base64
import datetime as dt
import json
import os
import sys
import time
from pathlib import Path
from zoneinfo import ZoneInfo

import requests

API = "https://api.buffer.com"
UPLOADS = "https://uploads.buffer.com/uploads"
TZ = ZoneInfo("Europe/Berlin")
DEFAULT_TIME = "18:00"
MAX_DAYS = 7
VIDEOS = Path("/mnt/project-files/tiktok-autopilot/videos")


def _key() -> str:
    return os.environ.get("BUFFER_API_KEY") or "placeholder-replaced-by-proxy"


def _headers(extra: dict | None = None) -> dict:
    h = {"Authorization": f"Bearer {_key()}"}
    h.update(extra or {})
    return h


def gql(query: str, variables: dict | None = None) -> dict:
    r = requests.post(API, json={"query": query, "variables": variables or {}},
                      headers=_headers(), timeout=60)
    r.raise_for_status()
    body = r.json()
    if body.get("errors"):
        raise RuntimeError(f"Buffer API error: {body['errors']}")
    return body["data"]


def tiktok_channel() -> tuple[str, str]:
    """Returns (organization id, TikTok channel id)."""
    orgs = gql("{ account { organizations { id } } }")["account"]["organizations"]
    for org in orgs:
        chans = gql("query($o: OrganizationId!){ channels(input:{organizationId:$o}) { id service } }",
                    {"o": org["id"]})["channels"]
        for ch in chans:
            if ch["service"] == "tiktok":
                return org["id"], ch["id"]
    raise RuntimeError("No TikTok channel connected in Buffer")


def upload_video(path: Path, org_id: str) -> str:
    def b64(s: str) -> str:
        return base64.b64encode(s.encode()).decode()

    data = path.read_bytes()
    headers = _headers({
        "Tus-Resumable": "1.0.0",
        "Content-Type": "application/offset+octet-stream",
        "Upload-Length": str(len(data)),
        "Upload-Metadata": f"filename {b64(path.name)},organizationId {b64(org_id)}",
    })
    for attempt in range(4):
        r = requests.post(UPLOADS, data=data, headers=headers, timeout=600)
        if r.status_code in (200, 201):
            return r.json()["id"]
        if r.status_code in (429, 502, 503, 504):
            time.sleep(int(r.headers.get("Retry-After", 30)))
            continue
        break
    raise RuntimeError(f"Upload failed ({r.status_code}): {r.text[:300]}")


def caption_text(meta: dict) -> str:
    caption = meta.get("caption", "").strip()
    tags = [f"#{h}" for h in meta.get("hashtags", []) if f"#{h}" not in caption]
    return " ".join([caption, *tags]).strip()


CREATE = """mutation($input: CreatePostInput!){ createPost(input:$input){
  ... on PostActionSuccess { post { id status dueAt } }
  ... on MutationError { message } } }"""


def create_post(channel_id: str, asset_id: str, text: str, due: dt.datetime | None) -> dict:
    inp = {
        "channelId": channel_id,
        "text": text,
        "schedulingType": "automatic",
        "mode": "customScheduled" if due else "shareNow",
        "aiAssisted": True,
        "assets": [{"video": {"id": asset_id, "metadata": {"thumbnailOffset": 1500}}}],
        "metadata": {"tiktok": {"isAiGenerated": True}},
    }
    if due:
        inp["dueAt"] = due.astimezone(dt.timezone.utc).isoformat().replace("+00:00", "Z")
    res = gql(CREATE, {"input": inp})["createPost"]
    if "post" not in res:
        raise RuntimeError(f"createPost failed: {res.get('message')}")
    return res["post"]


POSTS = """query($o: OrganizationId!, $after: String){
  posts(first:50, after:$after, input:{organizationId:$o}){
    pageInfo { hasNextPage endCursor }
    edges { node { id channelId status text dueAt sentAt externalLink metrics { name value } } } } }"""


def channel_posts(org_id: str, channel_id: str) -> list[dict]:
    """Every post of the channel in Buffer, whatever its status."""
    out, after = [], None
    while True:
        page = gql(POSTS, {"o": org_id, "after": after})["posts"]
        out += [e["node"] for e in page["edges"] if e["node"]["channelId"] == channel_id]
        if not page["pageInfo"]["hasNextPage"]:
            return out
        after = page["pageInfo"]["endCursor"]


def sent_posts(posts: list[dict]) -> list[dict]:
    """The published ones among `posts`, with their views (Buffer metrics)."""
    out = []
    for n in posts:
        if n["status"] != "sent" or not n.get("sentAt"):
            continue
        m = {x["name"]: x["value"] for x in n.get("metrics") or []}
        out.append({"id": n["id"], "sentAt": n["sentAt"], "text": n["text"][:70],
                    "views": m.get("Video Views"), "link": n.get("externalLink")})
    return sorted(out, key=lambda x: x["sentAt"])


def account_is_cold(posts: list[dict], min_posts: int = 3, min_age_h: int = 24) -> bool:
    """True when TikTok shows the account nobody: at least `min_posts` published
    posts older than `min_age_h` hours and not a single view on any of them.
    Every public video gets at least a handful of views unless TikTok keeps the
    account out of the feed (new-account trust check / suspected automation)."""
    cutoff = dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=min_age_h)
    old = [p for p in posts
           if dt.datetime.fromisoformat(p["sentAt"].replace("Z", "+00:00")) < cutoff]
    if len(old) < min_posts:
        return False
    return all((p["views"] or 0) == 0 for p in posts)


def berlin(iso: str) -> dt.datetime:
    return dt.datetime.fromisoformat(iso.replace("Z", "+00:00")).astimezone(TZ)


def busy_days(posts: list[dict]) -> set[dt.date]:
    """Berlin days on which a post was sent or is waiting to be sent."""
    return {berlin(p.get("sentAt") or p["dueAt"]).date() for p in posts
            if p["status"] != "error" and (p.get("sentAt") or p.get("dueAt"))}


def next_slot(busy: set[dt.date], time_: str, now: dt.datetime,
              max_days: int = MAX_DAYS) -> dt.datetime | None:
    """`time_` on the first free day from today on, or None if all are taken."""
    h, m = map(int, time_.split(":"))
    for d in range(max_days):
        day = now.date() + dt.timedelta(days=d)
        if day not in busy:
            return dt.datetime(day.year, day.month, day.day, h, m, tzinfo=TZ)
    return None


def stats() -> None:
    posts = sent_posts(channel_posts(*tiktok_channel()))
    for p in posts:
        print(f"{p['sentAt'][:16]}  {str(p['views']):>6} views  {p['text']}")
    print("account cold (0 views everywhere):", account_is_cold(posts))


def known_texts(posts: list[dict]) -> set[str]:
    """Captions that are already in Buffer (failed posts may be retried)."""
    return {p["text"].strip() for p in posts if p["status"] != "error"}


def waiting(videos: Path = VIDEOS) -> None:
    """List the metadata JSON of every delivered video that is not in Buffer."""
    known = known_texts(channel_posts(*tiktok_channel()))
    for mp4 in sorted(videos.glob("*/*.mp4")):
        meta = mp4.with_suffix(".json")
        if not meta.exists():
            continue
        data = json.loads(meta.read_text(encoding="utf-8"))
        if data.get("format") != "story" and caption_text(data) not in known:
            print(meta)


def main() -> None:
    if sys.argv[1:] == ["--stats"]:
        stats()
        return
    if sys.argv[1:] == ["--waiting"]:
        waiting()
        return
    ap = argparse.ArgumentParser()
    ap.add_argument("meta", nargs="+", help="metadata JSON(s) written by autopilot.render")
    ap.add_argument("--time", default=DEFAULT_TIME, help="Berlin time of the daily post")
    ap.add_argument("--now", action="store_true", help="post everything immediately")
    ap.add_argument("--max-days", type=int, default=MAX_DAYS,
                    help="how many days ahead to look for a free day")
    ap.add_argument("--story", action="store_true",
                    help="also post story videos (invented stories, see autopilot.story)")
    args = ap.parse_args()

    org_id, channel_id = tiktok_channel()
    posts = channel_posts(org_id, channel_id)
    if account_is_cold(sent_posts(posts)):
        print("warning: all published videos have 0 views", file=sys.stderr)
    known = known_texts(posts)
    busy = busy_days(posts)
    for mpath in map(Path, args.meta):
        meta = json.loads(mpath.read_text(encoding="utf-8"))
        if meta.get("format") == "story" and not args.story:
            print(json.dumps({"id": meta.get("id"), "skipped": "story video, needs --story"}), flush=True)
            continue
        text = caption_text(meta)
        if text in known:
            print(json.dumps({"id": meta.get("id"), "skipped": "already in Buffer"}), flush=True)
            continue
        now = dt.datetime.now(TZ)
        due = None if args.now else next_slot(busy, args.time, now, args.max_days)
        if due is None and not args.now:
            print(json.dumps({"id": meta.get("id"), "skipped": "no free day"}), flush=True)
            continue
        if due and due <= now + dt.timedelta(minutes=5):
            due = None  # today's time has passed: post right away
        video = mpath.parent / meta.get("file", mpath.with_suffix(".mp4").name)
        post = create_post(channel_id, upload_video(video, org_id), text, due)
        known.add(text)
        busy.add((due or now).date())
        print(json.dumps({"id": meta.get("id"), "post_id": post["id"],
                          "status": post["status"], "dueAt": post.get("dueAt")}), flush=True)


if __name__ == "__main__":
    main()
