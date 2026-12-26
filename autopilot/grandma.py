"""Render a minimalist "Would you eat this at Grandma's?" video.

Usage:
    python -m autopilot.grandma scripts/grandma/<id>.json [--out output] [--offline]
    python -m autopilot.grandma --next [--out output]   # next round from the idea queue

Format: plain white screen, two dishes per round (top and bottom), each named
by a calm voice. Intro line, 8-12 rounds, outro asking for a score in the
comments, so the video lands above 61 seconds for Creator Rewards.

Images come from FLUX 3.1 Fast (api.bfl.ai, same key as autopilot.render),
falling back to free Pollinations (about one image per 45 s per network). They
are cached per dish in `cache/dishes/`, so a dish is only generated once.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
import subprocess
import tempfile
import time
import urllib.parse
from pathlib import Path

import requests
from PIL import Image, ImageDraw, ImageFont, ImageOps

from autopilot.render import MIN_SECONDS, fetch_bfl, probe_duration, run

# Cloud sessions route HTTPS through a proxy with its own CA; edge-tts (aiohttp)
# only trusts it when SSL_CERT_FILE points at the bundle.
_CA = Path.home() / ".ccr" / "ca-bundle.crt"
if _CA.exists():
    os.environ.setdefault("SSL_CERT_FILE", str(_CA))

W, H, FPS = 1080, 1920, 30
BG = (255, 255, 255)
INK = (24, 24, 24)
MUTED = (150, 150, 150)
VOICE = "en-US-AndrewMultilingualNeural"
RATE = "-6%"
PLATE = 700  # px, square dish image size
CACHE = Path("cache/dishes")
FONTS = [
    "/usr/share/fonts/opentype/inter/Inter-Medium.otf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
]
DISH_PROMPT = (
    "{dish}, served on a plain white ceramic plate, seen from a 45 degree angle, "
    "isolated on a pure white seamless background, minimalist high-key studio food "
    "photography, soft natural shadow, realistic, appetizing, no text, no hands"
)


def font(size: int) -> ImageFont.FreeTypeFont:
    for f in FONTS:
        if Path(f).exists():
            return ImageFont.truetype(f, size)
    return ImageFont.load_default()


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


# ---------------------------------------------------------------- images
def fetch_dish(dish: str, offline: bool = False) -> Path:
    CACHE.mkdir(parents=True, exist_ok=True)
    path = CACHE / f"{slug(dish)}.png"
    if path.exists():
        return path
    if offline:
        img = Image.new("RGB", (PLATE, PLATE), BG)
        d = ImageDraw.Draw(img)
        d.ellipse((80, 80, PLATE - 80, PLATE - 80), outline=(210, 210, 210), width=6)
        d.text((PLATE // 2, PLATE // 2), dish, font=font(40), fill=MUTED, anchor="mm")
        img.save(path)
        return path
    prompt = DISH_PROMPT.format(dish=dish)
    data = fetch_bfl(prompt, aspect_ratio="1:1")
    if data:
        tmp = path.with_suffix(".jpg")
        tmp.write_bytes(data)
        ImageOps.fit(Image.open(tmp).convert("RGB"), (PLATE, PLATE)).save(path)
        tmp.unlink()
        return path
    url = ("https://image.pollinations.ai/prompt/"
           + urllib.parse.quote(prompt)
           + f"?width=1024&height=1024&seed={sum(map(ord, dish))}&nologo=true&model=flux")
    deadline = time.time() + 60 * 60
    while time.time() < deadline:
        try:
            r = requests.get(url, timeout=240)
        except requests.RequestException:
            time.sleep(10)
            continue
        if r.ok and r.headers.get("content-type", "").startswith("image"):
            tmp = path.with_suffix(".jpg")
            tmp.write_bytes(r.content)
            ImageOps.fit(Image.open(tmp).convert("RGB"), (PLATE, PLATE)).save(path)
            tmp.unlink()
            return path
        wait = 46
        m = re.search(r"Retry after (\d+)s", r.text)
        if m:
            wait = int(m.group(1)) + 2
        time.sleep(wait)
    raise RuntimeError(f"no image for {dish!r} within an hour")


def whiten(img: Image.Image) -> Image.Image:
    """Square crop, then scale colours so the photo's backdrop (sampled in the
    corners) becomes pure white. Smooth per-channel gain, so no speckles."""
    img = ImageOps.fit(img.convert("RGB"), (PLATE, PLATE))
    k = PLATE // 12
    corners = [img.crop(box) for box in ((0, 0, k, k), (PLATE - k, 0, PLATE, k),
                                         (0, PLATE - k, k, PLATE))]  # skip watermark corner
    bg = [sorted(c.resize((1, 1), Image.BOX).getpixel((0, 0))[ch] for c in corners)[1]
          for ch in range(3)]
    gains = [min(1.12, 255 / max(150, min(254, v - 2))) for v in bg]  # cap: no blown-out food
    bands = [band.point(lambda v, g=g: min(255, int(v * g))) for band, g in zip(img.split(), gains)]
    return Image.merge("RGB", bands)


_MASK: Image.Image | None = None


def fade_mask() -> Image.Image:
    """Round mask that fades the photo's edges (and the free-tier watermark in
    the corner) into the white page, so dishes float on white."""
    global _MASK
    if _MASK is None:
        small = 190
        m = Image.new("L", (small, small), 0)
        px = m.load()
        c = (small - 1) / 2
        for y in range(small):
            for x in range(small):
                r = ((x - c) ** 2 + (y - c) ** 2) ** 0.5 / c
                px[x, y] = int(255 * min(1.0, max(0.0, (0.98 - r) / 0.12)))
        _MASK = m.resize((PLATE, PLATE), Image.BILINEAR)
    return _MASK


# ---------------------------------------------------------------- voice
async def _tts(text: str, mp3: Path) -> None:
    import edge_tts
    import edge_tts.communicate as ec
    if _CA.exists():  # edge-tts pins certifi; trust the proxy CA as well
        import ssl
        ec.SSL_CTX = ssl.create_default_context(cafile=str(_CA))
    await edge_tts.Communicate(text, VOICE, rate=RATE).save(str(mp3))


def say(text: str, work: Path, name: str, pad: float, offline: bool) -> tuple[Path, float]:
    wav = work / f"{name}.wav"
    if offline:
        dur = 0.4 * len(text.split()) + pad
        run(["ffmpeg", "-y", "-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo",
             "-t", f"{dur:.2f}", str(wav)])
        return wav, dur
    mp3 = work / f"{name}.mp3"
    for attempt in range(6):
        try:
            asyncio.run(_tts(text, mp3))
            break
        except Exception:  # the service drops connections now and then
            if attempt == 5:
                raise
            time.sleep(10 * (attempt + 1))
    run(["ffmpeg", "-y", "-i", str(mp3), "-af", f"apad=pad_dur={pad}",
         "-ar", "44100", "-ac", "2", str(wav)])
    return wav, probe_duration(wav)


# ---------------------------------------------------------------- frames
def frame(top: tuple[str, Path] | None, bottom: tuple[str, Path] | None,
          header: str, counter: str) -> Image.Image:
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)
    d.text((W // 2, 150), header, font=font(40), fill=MUTED, anchor="mm")
    if counter:
        d.text((W // 2, H - 70), counter, font=font(34), fill=MUTED, anchor="mm")
    x = (W - PLATE) // 2
    for slot, y in ((top, 220), (bottom, 1010)):
        if slot is None:
            continue
        name, path = slot
        dish = whiten(Image.open(path))
        img.paste(dish, (x, y), fade_mask())
        size = 46  # shrink long dish names so they stay in frame
        while size > 24 and d.textlength(name, font=font(size)) > W - 100:
            size -= 2
        d.text((W // 2, y + PLATE + 14), name, font=font(size), fill=INK, anchor="mt")
    return img


def still_clip(img: Image.Image, wav: Path, dur: float, out: Path) -> None:
    png = out.with_suffix(".png")
    img.save(png)
    run(["ffmpeg", "-y", "-loop", "1", "-framerate", str(FPS), "-i", str(png),
         "-i", str(wav), "-t", f"{dur:.3f}", "-c:v", "libx264", "-preset", "veryfast",
         "-tune", "stillimage", "-pix_fmt", "yuv420p", "-r", str(FPS),
         "-c:a", "aac", "-b:a", "160k", "-ar", "44100", "-ac", "2", str(out)])


# ---------------------------------------------------------------- main
def render(script_path: Path, out_dir: Path, offline: bool = False) -> Path:
    s = json.loads(script_path.read_text(encoding="utf-8"))
    vid = s["id"]
    header = s.get("header", "WOULD YOU EAT THIS AT GRANDMA'S?")
    out_dir.mkdir(parents=True, exist_ok=True)
    pairs = s["pairs"]
    images = {}
    for a, b in pairs:
        for dish in (a, b):
            print(f"[{vid}] image: {dish}")
            images[dish] = fetch_dish(dish, offline)

    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        clips: list[Path] = []

        def add(img: Image.Image, text: str, pad: float) -> None:
            i = len(clips)
            wav, dur = say(text, work, f"a{i:03d}", pad, offline)
            clip = work / f"c{i:03d}.mp4"
            still_clip(img, wav, dur, clip)
            clips.append(clip)

        add(frame(None, None, header, ""), s["intro"], 0.5)
        for n, (a, b) in enumerate(pairs, 1):
            counter = f"{n} / {len(pairs)}"
            A, B = (a, images[a]), (b, images[b])
            add(frame(A, None, header, counter), f"{a}.", 0.35)
            add(frame(A, B, header, counter), f"Or {b}.", 2.2)
        add(frame(None, None, header, ""), s["outro"], 1.0)

        concat = work / "concat.txt"
        concat.write_text("".join(f"file '{c}'\n" for c in clips))
        final = out_dir / f"{vid}.mp4"
        run(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(concat),
             "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-pix_fmt", "yuv420p",
             "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", str(final)])

    duration = probe_duration(final)
    meta = {
        "id": vid, "format": "grandma", "title": s.get("title", ""),
        "caption": s.get("caption", ""), "hashtags": s.get("hashtags", []),
        "duration": round(duration, 1), "monetizable_length": duration >= MIN_SECONDS,
        "ai_generated": True, "file": final.name,
    }
    (out_dir / f"{vid}.json").write_text(json.dumps(meta, indent=2, ensure_ascii=False))
    print(f"[{vid}] done: {final} ({duration:.1f}s)")
    return final


QUEUE = Path("/mnt/project-files/tiktok-autopilot/ideas/backlog.json")


def script_from_queue(queue: Path = QUEUE, scripts_dir: Path = Path("scripts/grandma")) -> Path:
    """Take the next `new` round from the idea queue (soonest `expires` first,
    then oldest), write its script JSON and mark the round `in_progress`."""
    import datetime as dt
    data = json.loads(queue.read_text(encoding="utf-8"))
    today = dt.date.today().isoformat()
    rounds = [r for r in data.get("grandma_rounds", [])
              if r.get("status", "new") == "new" and (r.get("expires") or "9999") >= today]
    if not rounds:
        raise SystemExit("no new grandma round in the queue")
    rounds.sort(key=lambda r: (r.get("expires") or "9999", r.get("added_at", r["id"])))
    r = rounds[0]
    pairs = r["pairs"][:12]
    theme = r.get("theme", "")
    vid = f"{today}-{slug(r['id'].split('-grandma-')[-1])}-grandma"
    script = {
        "id": vid,
        "format": "grandma",
        "round_id": r["id"],
        "title": f"Would you eat this? {theme}".strip(),
        "intro": "Grandma made two dishes. You have to eat one.",
        "outro": "Count how many you would actually eat. Comment your score.",
        "caption": f"Would you eat this? {theme} edition 👵🍽️ Comment your score",
        "hashtags": ["food", "grandma", "wouldyourather", "foodtok", "retrofood"],
        "pairs": pairs,
    }
    scripts_dir.mkdir(parents=True, exist_ok=True)
    out = scripts_dir / f"{vid}.json"
    out.write_text(json.dumps(script, indent=2, ensure_ascii=False), encoding="utf-8")
    r["status"] = "in_progress"
    r["video_id"] = vid
    queue.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"round {r['id']} -> {out}")
    return out


def mark_used(script_path: Path, queue: Path = QUEUE) -> None:
    s = json.loads(script_path.read_text(encoding="utf-8"))
    if not s.get("round_id") or not queue.exists():
        return
    data = json.loads(queue.read_text(encoding="utf-8"))
    for r in data.get("grandma_rounds", []):
        if r["id"] == s["round_id"]:
            r["status"] = "used"
            r["video_id"] = s["id"]
    queue.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("scripts", nargs="*", type=Path)
    ap.add_argument("--next", action="store_true",
                    help="write a script for the next queued round, then render it")
    ap.add_argument("--out", type=Path, default=Path("output"))
    ap.add_argument("--offline", action="store_true")
    a = ap.parse_args()
    scripts = list(a.scripts)
    if a.next:
        scripts.append(script_from_queue())
    if not scripts:
        ap.error("give script files or --next")
    for p in scripts:
        render(p, a.out, a.offline)
        if not a.offline:
            mark_used(p)


if __name__ == "__main__":
    main()
