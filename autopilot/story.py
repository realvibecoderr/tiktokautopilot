"""Render a story video: two silent videos above each other, a narrator tells an
invented story, big captions carry it. The cutting is done by api-cut.

Usage:
    python -m autopilot.story scripts/story/<id>.json [--out output]
    python -m autopilot.story scripts/story/<id>.json --check   # only check the script

api-cut is a separate program with its own Python environment (its voice needs
PyTorch), so it is called as a command: $APICUT, else `.venv-apicut/bin/apicut`,
else `apicut` on the PATH. Setup: prompts/story_writer.md.

Script JSON:
    id, title, caption, hashtags
    text      list of paragraphs, api-cut markup: *key word*, [boom], [pause], ...
    language  default "en"
    top       list of clips for the upper half
    bottom    list of clips for the lower half; without it a new marble run is
              made for this story (autopilot.marbles), always different
A clip is a file path, or the name of an entry in `footage/sources.json`, which
is downloaded once into `cache/footage/`.

The metadata JSON has "format": "story". autopilot.post leaves those videos out
unless it is started with --story.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import tempfile
import zlib
from pathlib import Path

import requests

from autopilot.render import MIN_SECONDS, probe_duration, run

SOURCES = Path("footage/sources.json")
CACHE = Path("cache/footage")
SOUNDS = {"boom", "knock", "heartbeat", "whoosh", "riser", "static"}
MIN_WORDS, MAX_WORDS = 190, 260
SHOT = 6.0  # seconds until the upper picture changes


def apicut() -> str:
    local = Path(".venv-apicut/bin/apicut")
    found = os.environ.get("APICUT") or (str(local) if local.exists() else shutil.which("apicut"))
    if not found:
        raise SystemExit("api-cut is not installed, see prompts/story_writer.md")
    return found


def problems(s: dict) -> list[str]:
    """Everything that is wrong with a script, before minutes go into the voice."""
    out = [f"missing: {k}" for k in ("id", "caption", "text", "top") if not s.get(k)]
    if out:
        return out
    text = "\n".join(s["text"])
    if unknown := set(re.findall(r"\[(\w+)\]", text)) - SOUNDS - {"pause"}:
        out.append(f"unknown sounds: {sorted(unknown)}")
    if any(p.count("*") % 2 for p in s["text"]):
        out.append("a * is not closed in its paragraph")
    words = len(re.sub(r"\[\w+\]|\*", " ", text).split())
    if not MIN_WORDS <= words <= MAX_WORDS:
        out.append(f"{words} spoken words, should be {MIN_WORDS} to {MAX_WORDS}")
    known = sources()
    for clip in [*s["top"], *s.get("bottom", [])]:
        if clip not in known and not Path(clip).exists():
            out.append(f"clip is neither a file nor in {SOURCES}: {clip}")
    return out


def sources() -> dict[str, dict]:
    if not SOURCES.exists():
        return {}
    return {c["name"]: c for c in json.loads(SOURCES.read_text(encoding="utf-8"))["clips"]}


def fetch(clip: str) -> Path:
    """Path of a clip, downloaded first if it is a name from the source list."""
    entry = sources().get(clip)
    if entry is None:
        return Path(clip).resolve()
    target = CACHE / f"{clip}.mp4"
    if not target.exists():
        print(f"  footage: {clip}", flush=True)
        CACHE.mkdir(parents=True, exist_ok=True)
        r = requests.get(entry["url"], timeout=300)
        r.raise_for_status()
        part = target.with_suffix(".part")
        part.write_bytes(r.content)
        part.replace(target)
    return target.resolve()


def shots(clips: list[Path], folder: Path) -> list[Path]:
    """Cut clips into short shots and mix them: the first shot of every clip,
    then the second of every clip, and so on."""
    folder.mkdir(parents=True, exist_ok=True)
    found = []
    for n, clip in enumerate(clips):
        length = probe_duration(clip)
        count = max(1, round(length / SHOT))
        for i in range(count):
            out = folder / f"{i:02d}-{n:02d}.mp4"
            run(["ffmpeg", "-y", "-ss", f"{i * length / count:.3f}", "-i", str(clip),
                 "-t", f"{length / count:.3f}", "-an", "-c:v", "libx264", "-preset", "veryfast",
                 "-crf", "17", "-pix_fmt", "yuv420p", str(out)])
            found.append(out)
    return sorted(found)


def render(script_path: Path, out_dir: Path) -> Path:
    s = json.loads(script_path.read_text(encoding="utf-8"))
    if bad := problems(s):
        raise SystemExit(f"{script_path}:\n  " + "\n  ".join(bad))
    vid, command = s["id"], apicut()
    top, bottom = ([fetch(c) for c in s.get(side, [])] for side in ("top", "bottom"))
    home = Path("cache/apicut").resolve()
    home.mkdir(parents=True, exist_ok=True)
    text = home / f"{vid}.txt"
    text.write_text("\n".join(s["text"]), encoding="utf-8")

    with tempfile.TemporaryDirectory() as tmp:
        if not bottom:
            from autopilot import marbles
            print(f"[{vid}] marble run", flush=True)
            bottom = [marbles.make(Path(tmp) / "marbles.mp4", zlib.crc32(vid.encode()))]
        top = shots(top, Path(tmp) / "top")
        print(f"[{vid}] narrating and rendering, the voice alone takes several minutes", flush=True)
        done = subprocess.run(
            [command, "story", str(text), "--top", *map(str, top), "--bottom", *map(str, bottom),
             "--language", s.get("language", "en")],
            stdout=subprocess.PIPE, text=True, env={**os.environ, "APICUT_HOME": str(home)})
    lines = done.stdout.strip().splitlines()
    if done.returncode or not lines or not Path(lines[-1]).is_file():
        raise RuntimeError(f"api-cut failed ({done.returncode}): {done.stdout[-2000:]}")
    out_dir.mkdir(parents=True, exist_ok=True)
    final = out_dir / f"{vid}.mp4"
    shutil.move(lines[-1], final)

    duration = probe_duration(final)
    meta = {
        "id": vid, "format": "story", "title": s.get("title", ""),
        "caption": s["caption"], "hashtags": s.get("hashtags", []),
        "duration": round(duration, 1), "monetizable_length": duration >= MIN_SECONDS,
        "ai_generated": True, "file": final.name,
    }
    (out_dir / f"{vid}.json").write_text(json.dumps(meta, indent=2, ensure_ascii=False))
    if duration < MIN_SECONDS:
        print(f"  ! only {duration:.1f}s, below {MIN_SECONDS}s: lengthen the story")
    print(f"[{vid}] done: {final} ({duration:.1f}s)")
    return final


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("scripts", nargs="+", type=Path)
    ap.add_argument("--out", type=Path, default=Path("output"))
    ap.add_argument("--check", action="store_true", help="only check the scripts")
    a = ap.parse_args()
    failed = False
    for p in a.scripts:
        if a.check:
            bad = problems(json.loads(p.read_text(encoding="utf-8")))
            failed = failed or bool(bad)
            print(f"{p}: {'; '.join(bad) or 'ok'}")
        else:
            render(p, a.out)
    raise SystemExit(failed)


if __name__ == "__main__":
    main()
