"""Render a TikTok video from a script JSON.

Usage:
    python -m autopilot.render scripts/example.json [--out output] [--offline]

Pipeline per scene: narration (edge-tts, with word timings) -> image
(FLUX 3.1 Fast via api.bfl.ai, falling back to Pollinations) -> slow zoom/pan clip. Scenes are joined, word-level
captions are burned in, and a metadata JSON is written next to the MP4.

--offline skips the network: silent audio with estimated word timings and
placeholder images. Use it to test the video pipeline without internet.
"""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import os
import random
import re
import ssl
import subprocess
import sys
import tempfile
import time
import urllib.parse
from dataclasses import dataclass
from pathlib import Path

import requests
from PIL import Image, ImageDraw, ImageFilter, ImageFont

W, H, FPS = 1080, 1920, 30
MIN_SECONDS = 61.0  # Creator Rewards only pays for videos longer than one minute
DEFAULT_VOICE = "en-US-AndrewMultilingualNeural"
FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
IMAGE_STYLE = (
    "cinematic, dramatic lighting, highly detailed, vertical composition, "
    "no text, no watermark"
)


@dataclass
class Word:
    text: str
    start: float  # seconds, relative to the scene
    end: float


def run(cmd: list[str]) -> None:
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        sys.stderr.write(proc.stderr[-3000:])
        raise RuntimeError(f"command failed: {' '.join(cmd[:4])} ...")


def probe_duration(path: Path) -> float:
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "default=nw=1:nk=1", str(path)],
        capture_output=True, text=True, check=True,
    ).stdout.strip()
    return float(out)


# ---------------------------------------------------------------- narration
def _use_env_ca(edge_tts_module) -> None:
    """edge-tts pins certifi's CA list; honor SSL_CERT_FILE (e.g. behind a
    TLS-inspecting proxy such as the cloud sandbox) by swapping its context."""
    cafile = os.environ.get("SSL_CERT_FILE")
    if not cafile or not os.path.exists(cafile):
        return
    ctx = ssl.create_default_context(cafile=cafile)
    import edge_tts.communicate as comm
    if hasattr(comm, "SSL_CTX"):
        comm.SSL_CTX = ctx


async def _tts(text: str, voice: str, rate: str, mp3: Path) -> list[Word]:
    import edge_tts

    _use_env_ca(edge_tts)
    words: list[Word] = []
    comm = edge_tts.Communicate(text, voice, rate=rate, boundary="WordBoundary")
    with open(mp3, "wb") as f:
        async for chunk in comm.stream():
            if chunk["type"] == "audio":
                f.write(chunk["data"])
            elif chunk["type"] == "WordBoundary":
                start = chunk["offset"] / 1e7
                words.append(Word(chunk["text"], start, start + chunk["duration"] / 1e7))
    return words


def _restore_punctuation(words: list[Word], text: str) -> list[Word]:
    """edge-tts word boundaries drop punctuation; copy it back from the script
    so caption groups break at sentence ends instead of running across them."""
    tokens = text.split()
    norm = lambda t: re.sub(r"[^a-z0-9]", "", t.lower())
    ti = 0
    for w in words:
        key = norm(w.text)
        for j in range(ti, min(ti + 3, len(tokens))):
            if key and norm(tokens[j]).startswith(key):
                trail = re.search(r"[.,?!:;]+$", tokens[j])
                if trail and norm(tokens[j]) == key and not w.text.endswith(trail.group()):
                    w.text += trail.group()
                ti = j + 1
                break
    return words


def narrate(text: str, voice: str, rate: str, workdir: Path, idx: int,
            offline: bool) -> tuple[Path, list[Word], float]:
    wav = workdir / f"scene{idx:02d}.wav"
    if offline:
        tokens = text.split()
        per_word = 0.36
        words = [Word(t, i * per_word, (i + 0.9) * per_word) for i, t in enumerate(tokens)]
        dur = len(tokens) * per_word + 0.4
        run(["ffmpeg", "-y", "-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo",
             "-t", f"{dur:.2f}", str(wav)])
        return wav, words, dur
    mp3 = workdir / f"scene{idx:02d}.mp3"
    for attempt in range(15):
        try:
            words = asyncio.run(_tts(text, voice, rate, mp3))
            break
        except Exception as e:  # the service drops connections now and then
            if attempt == 14:
                raise
            print(f"  . voice retry {attempt + 1}: {type(e).__name__}")
            time.sleep(min(30, 5 * (attempt + 1)))
    words = _restore_punctuation(words, text)
    # pad a short pause after each scene so cuts don't feel rushed
    run(["ffmpeg", "-y", "-i", str(mp3), "-af", "apad=pad_dur=0.25",
         "-ar", "44100", "-ac", "2", str(wav)])
    return wav, words, probe_duration(wav)


# ---------------------------------------------------------------- images
def placeholder_image(prompt: str, path: Path, seed: int) -> None:
    rnd = random.Random(seed)
    c1 = tuple(rnd.randint(10, 90) for _ in range(3))
    c2 = tuple(rnd.randint(90, 200) for _ in range(3))
    img = Image.new("RGB", (W, H), c1)
    draw = ImageDraw.Draw(img)
    for y in range(H):
        t = y / H
        draw.line([(0, y), (W, y)], fill=tuple(int(a + (b - a) * t) for a, b in zip(c1, c2)))
    font = ImageFont.truetype(FONT, 44)
    draw.multiline_text((80, 300), "\n".join(_wrap(prompt, 32)[:6]), font=font,
                        fill=(255, 255, 255))
    img.save(path, quality=92)


# FLUX 3.1 Image (fast mode) from Black Forest Labs, about $0.015 per image.
# The key is sent as header x-key: env BFL_API_KEY, or a network secret that
# the cloud proxy injects for api.bfl.ai (then the placeholder below is
# replaced). Without credit or access the run falls back to Pollinations.
BFL_KEY = os.environ.get("BFL_API_KEY", "injected-by-proxy")
BFL_URL = os.environ.get("BFL_API_URL", "https://api.bfl.ai/v1/flux-3.1-image")
BFL_RESOLUTION = os.environ.get("BFL_RESOLUTION", "1MP")
_bfl_disabled = os.environ.get("IMAGE_PROVIDER", "").lower() == "pollinations"


def fetch_bfl(prompt: str, aspect_ratio: str = "9:16") -> bytes | None:
    """One FLUX 3.1 Fast image as bytes, or None (and stop trying) on failure."""
    global _bfl_disabled
    if _bfl_disabled:
        return None
    headers = {"x-key": BFL_KEY, "accept": "application/json"}
    body = {"prompt": prompt, "aspect_ratio": aspect_ratio, "resolution": BFL_RESOLUTION,
            "mode": "fast", "output_format": "jpeg"}
    reason = ""
    for attempt in range(3):
        try:
            r = requests.post(BFL_URL, headers=headers, json=body, timeout=60)
            if r.status_code in (401, 402, 403):
                reason = f"HTTP {r.status_code} (key missing or no credit): {r.text[:120]}"
                break
            if r.status_code == 429:
                time.sleep(10 * (attempt + 1))
                continue
            r.raise_for_status()
            poll = r.json()["polling_url"]
        except (requests.RequestException, KeyError, ValueError) as e:
            reason = f"request error: {e}"
            time.sleep(3)
            continue
        # Submitted and paid: from here on never submit again. Polling and
        # result hosts vary by region (api.*.bfl.ai, delivery-*.bfl.ai), so
        # the network must allow *.bfl.ai.
        try:
            deadline = time.time() + 180
            while time.time() < deadline:
                time.sleep(1.0)
                res = requests.get(poll, headers=headers, timeout=30).json()
                status = res.get("status")
                if status == "Ready":
                    url = res["result"]["sample"]
                    try:
                        img = requests.get(url, timeout=60)
                        img.raise_for_status()
                        return img.content
                    except requests.RequestException as e:
                        # Paid but not downloadable (e.g. host not allowed):
                        # stop here instead of paying for retries.
                        host = urllib.parse.urlparse(url).hostname
                        print(f"  ! FLUX image not downloadable from {host}: {e}")
                        _bfl_disabled = True
                        return None
                if status in ("Error", "Failed", "Request Moderated",
                              "Content Moderated", "Task not found"):
                    print(f"  ! FLUX {status}: {str(res)[:120]}")
                    return None  # this prompt only; Pollinations tries it
            reason = "timed out waiting for the result"
        except (requests.RequestException, KeyError, ValueError) as e:
            reason = f"result not reachable: {e}"
        break
    print(f"  ! FLUX unavailable ({reason}); using Pollinations for this run")
    _bfl_disabled = True
    return None


# Pollinations free tier: 1 image per ~45 s per network. A key from
# https://enter.pollinations.ai lifts the limit (env POLLINATIONS_API_KEY).
POLL_KEY = os.environ.get("POLLINATIONS_API_KEY", "")
MIN_INTERVAL = 0 if POLL_KEY else 46.0
_last_request = 0.0


def fetch_image(prompt: str, path: Path, seed: int, offline: bool,
                cache_dir: Path | None = None) -> None:
    global _last_request
    if offline:
        placeholder_image(prompt, path, seed)
        return
    full = f"{prompt}, {IMAGE_STYLE}"
    cached = None
    if cache_dir:
        cache_dir.mkdir(parents=True, exist_ok=True)
        key = hashlib.md5(f"{full}|{seed}".encode()).hexdigest()
        cached = cache_dir / f"{key}.jpg"
        if cached.exists():
            path.write_bytes(cached.read_bytes())
            return
    data = fetch_bfl(full)
    if data:
        path.write_bytes(data)
        img = Image.open(path).convert("RGB")
        if img.size != (W, H):
            img = _cover(img)
        img.save(path, quality=92)
        if cached:
            cached.write_bytes(path.read_bytes())
        return
    url = (
        "https://image.pollinations.ai/prompt/" + urllib.parse.quote(full)
        + f"?width={W}&height={H}&seed={seed}&nologo=true&model=flux"
    )
    headers = {"Authorization": f"Bearer {POLL_KEY}"} if POLL_KEY else {}
    for attempt in range(60):  # the free limit is per network and may be shared
        wait = _last_request + MIN_INTERVAL - time.time()
        if wait > 0:
            time.sleep(wait)
        try:
            r = requests.get(url, headers=headers, timeout=180)
            if r.ok and r.headers.get("content-type", "").startswith("image"):
                path.write_bytes(r.content)
                img = Image.open(path).convert("RGB")
                if img.size != (W, H):
                    img = _cover(img)
                img.save(path, quality=92)
                if cached:
                    cached.write_bytes(path.read_bytes())
                _last_request = time.time()
                return
            m = re.search(r"Retry after (\d+)s", r.text)
            if m:  # rate limited: wait exactly as long as asked
                print(f"  . rate limited ({r.status_code}), retry in {m.group(1)}s")
                time.sleep(int(m.group(1)) + 1)  # be first in line when it opens
                continue
            print(f"  ! image HTTP {r.status_code}: {r.text[:120]}")
        except requests.RequestException as e:
            print(f"  ! image request error: {e}")
        time.sleep(min(5 * (attempt + 1), 30))
    print(f"  ! image failed, using placeholder: {prompt[:50]}")
    placeholder_image(prompt, path, seed)


def _cover(img: Image.Image) -> Image.Image:
    scale = max(W / img.width, H / img.height)
    img = img.resize((int(img.width * scale) + 1, int(img.height * scale) + 1),
                     Image.LANCZOS)
    left, top = (img.width - W) // 2, (img.height - H) // 2
    return img.crop((left, top, left + W, top + H))


def _wrap(text: str, width: int) -> list[str]:
    lines, cur = [], ""
    for w in text.split():
        if len(cur) + len(w) + 1 > width and cur:
            lines.append(cur)
            cur = w
        else:
            cur = f"{cur} {w}".strip()
    if cur:
        lines.append(cur)
    return lines


# ---------------------------------------------------------------- scenes
def scene_clip(image: Path, audio: Path, dur: float, out: Path, idx: int) -> None:
    """Slow Ken Burns move over the image, alternating zoom in / out."""
    frames = max(1, int(dur * FPS))
    zoom_in = idx % 2 == 0
    z = "1+0.12*on/{n}".format(n=frames) if zoom_in else "1.12-0.12*on/{n}".format(n=frames)
    # pan direction varies per scene for a bit of life
    x = ["iw/2-(iw/zoom/2)", "(iw-iw/zoom)*on/{n}", "(iw-iw/zoom)*(1-on/{n})"][idx % 3].format(n=frames)
    vf = (
        f"scale={W*2}:{H*2},zoompan=z='{z}':x='{x}':y='ih/2-(ih/zoom/2)'"
        f":d={frames}:s={W}x{H}:fps={FPS},format=yuv420p"
    )
    run(["ffmpeg", "-y", "-loop", "1", "-i", str(image), "-i", str(audio),
         "-vf", vf, "-t", f"{dur:.3f}", "-c:v", "libx264", "-preset", "veryfast",
         "-crf", "20", "-c:a", "aac", "-b:a", "160k", "-shortest", str(out)])


# ---------------------------------------------------------------- captions
def _ts(t: float) -> str:
    h, rem = divmod(max(t, 0), 3600)
    m, s = divmod(rem, 60)
    return f"{int(h)}:{int(m):02d}:{s:05.2f}"


def build_ass(words: list[Word], hook: str, path: Path) -> None:
    """Word-by-word captions in groups of up to 3, active word highlighted."""
    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {W}
PlayResY: {H}

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Cap,DejaVu Sans,86,&H00FFFFFF,&H00FFFFFF,&H00000000,&H64000000,-1,0,0,0,100,100,0,0,1,6,3,5,60,60,0,1
Style: Hook,DejaVu Sans,72,&H0000E1FF,&H00FFFFFF,&H00000000,&HAA000000,-1,0,0,0,100,100,0,0,3,18,0,8,70,70,260,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    lines = []
    if hook:
        lines.append(f"Dialogue: 1,{_ts(0)},{_ts(2.8)},Hook,,0,0,0,,{{\\fad(150,250)}}{hook}")
    groups: list[list[Word]] = []
    for w in words:
        if groups and len(groups[-1]) < 3 and not groups[-1][-1].text.endswith((".", "?", "!", ",")):
            groups[-1].append(w)
        else:
            groups.append([w])
    for gi, g in enumerate(groups):
        g_end = groups[gi + 1][0].start if gi + 1 < len(groups) else g[-1].end + 0.3
        for wi, w in enumerate(g):
            start = w.start
            end = g[wi + 1].start if wi + 1 < len(g) else g_end
            parts = []
            for j, other in enumerate(g):
                t = other.text.upper()
                parts.append("{\\c&H0000E1FF&}" + t + "{\\c&HFFFFFF&}" if j == wi else t)
            lines.append(
                f"Dialogue: 0,{_ts(start)},{_ts(end)},Cap,,0,0,0,,{{\\pos({W//2},{int(H*0.62)})}}"
                + " ".join(parts)
            )
    path.write_text(header + "\n".join(lines) + "\n", encoding="utf-8")


# ---------------------------------------------------------------- main
def render(script_path: Path, out_dir: Path, offline: bool = False) -> Path:
    script = json.loads(script_path.read_text(encoding="utf-8"))
    vid = script["id"]
    voice = script.get("voice", DEFAULT_VOICE)
    rate = script.get("rate", "+8%")
    out_dir.mkdir(parents=True, exist_ok=True)
    seed_base = int(hashlib.md5(vid.encode()).hexdigest(), 16) % 100000  # stable across runs

    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        clips, all_words, t0 = [], [], 0.0
        for i, scene in enumerate(script["scenes"]):
            print(f"[{vid}] scene {i + 1}/{len(script['scenes'])}")
            wav, words, dur = narrate(scene["text"], voice, rate, work, i, offline)
            img = work / f"scene{i:02d}.jpg"
            fetch_image(scene["image_prompt"], img, seed_base + i, offline,
                        out_dir / ".image-cache")
            clip = work / f"scene{i:02d}.mp4"
            scene_clip(img, wav, dur, clip, i)
            clips.append(clip)
            all_words += [Word(w.text, w.start + t0, w.end + t0) for w in words]
            t0 += probe_duration(clip)

        concat = work / "concat.txt"
        concat.write_text("".join(f"file '{c}'\n" for c in clips))
        joined = work / "joined.mp4"
        run(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(concat),
             "-c", "copy", str(joined)])

        ass = work / "captions.ass"
        build_ass(all_words, script.get("hook_text", ""), ass)
        final = out_dir / f"{vid}.mp4"
        run(["ffmpeg", "-y", "-i", str(joined), "-vf", f"ass={ass}",
             "-c:v", "libx264", "-preset", "medium", "-crf", "21",
             "-c:a", "copy", "-movflags", "+faststart", str(final)])

    duration = probe_duration(final)
    meta = {
        "id": vid,
        "title": script.get("title", ""),
        "caption": script.get("caption", ""),
        "hashtags": script.get("hashtags", []),
        "duration": round(duration, 1),
        "monetizable_length": duration >= MIN_SECONDS,
        "ai_generated": True,  # must be labeled as AI content when posting
        "file": final.name,
    }
    (out_dir / f"{vid}.json").write_text(json.dumps(meta, indent=2, ensure_ascii=False))
    if duration < MIN_SECONDS:
        print(f"  ! only {duration:.1f}s, below {MIN_SECONDS}s: lengthen the script")
    print(f"[{vid}] done: {final} ({duration:.1f}s)")
    return final


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("scripts", nargs="+", type=Path)
    ap.add_argument("--out", type=Path, default=Path("output"))
    ap.add_argument("--offline", action="store_true")
    args = ap.parse_args()
    for s in args.scripts:
        render(s, args.out, args.offline)


if __name__ == "__main__":
    main()
