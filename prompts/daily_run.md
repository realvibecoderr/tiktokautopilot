# Daily autopilot run (3 chart videos + 1 Grandma video per day)

Run this once per day. Goal: three finished, monetizable videos (65-90 s)
for the finance/economics explainer account in the **chart format** (Manim:
animated charts, numbers and text on a dark background, real data, voice-over),
plus one Grandma video, all posted to TikTok automatically. Master picked the
chart format on 2026-12-21; it replaces the AI-image explainers and costs
nothing per video (no image API).

Videos per day: **3 chart + 1 Grandma** (decided 2026-12-21). Do not post more
than 4 a day: the account is new and still gets almost no views. Do it all without asking questions; report the result at the end.

## 1. Get the latest code

```
git fetch origin
git log --oneline -1 origin/main
```
If `autopilot/render.py` on your branch has no `fetch_bfl`, the
latest pipeline is not merged into `main` yet: `git merge --no-edit
origin/claude/project-thread-sw7fwb`.

Then install (Manim needs Pango/Cairo; system pip fails on one of its
dependencies, so use a venv):
```
sudo apt-get install -y libpango1.0-dev libcairo2-dev pkg-config
python3 -m venv .venv && .venv/bin/pip install -U pip setuptools wheel
.venv/bin/pip install -r requirements.txt
```
Blender (3D hook scenes, Master's preferred look since 2026-12-21): `bpy` from
PyPI needs Python 3.11, in its own venv next to the Manim one:
```
python3.11 -m venv .venv-bpy && .venv-bpy/bin/pip install bpy
```
(download.blender.org is blocked; PyPI works. ~370 MB.)

Run every `python -m autopilot...` command below with `.venv/bin/python`, and
`export SSL_CERT_FILE=~/.ccr/ca-bundle.crt` (edge-tts needs it behind the proxy).

## 2. Pick three new topics

- Idea queue: `/mnt/project-files/tiktok-autopilot/ideas/backlog.json`
  (field `topics`, filled twice a day by the idea scout, see
  `prompts/idea_scout.md`). Read it fresh right before you change it. Take the
  three `status: "new"` topics with the highest `score` (count `fit_3d` >= 2
  as +1 point, Master prefers the 3D look); on a tie prefer
  `timely` ones with the nearest `expires`. Set them to `"in_progress"` now and
  to `"used"` after rendering (add `"video_id"`). Never delete entries.
- If the queue is missing or empty: choose topics yourself. Never repeat a
  topic: check every file name under `scripts/` on all remote branches
  (`git ls-tree -r --name-only origin/<branch> scripts/` for each
  `git branch -r`) and the queue's used entries.
- Niche and rules: `prompts/script_writer.md`. Use the idea's `hook`, `beats`
  and `sources` as the outline. Check facts on the web when unsure; drop a
  claim rather than guess.

## 3. Write and render (chart format)

Prefer topics that have numbers to show (prices over time, costs, margins,
comparisons). Write `scripts/chart/<YYYY-MM-DD>-<slug>.json` for each video
(schema and visual types: docstring of `autopilot/chart.py`, example:
`scripts/chart/2026-12-21-why-coke-cost-5-cents-for-73-years.json`), check
215-250 spoken words, then render one after the other:

```
.venv/bin/python -m autopilot.chart scripts/chart/<file>.json --out output
```
Rules for the chart format:
- **Scene 1 is a 3D hook rendered in Blender** (`3d_coin`, `3d_text` or
  `3d_bars`, see the docstring of `autopilot/blender3d.py`; use the idea's
  `scene_3d` if it has one). It is Master's favourite look. Keep the hook
  narration short (one or two sentences, 5-9 s): each 3D second costs about
  3 minutes of rendering (9 s max, longer narration holds the last shot).
  Put a short `title` (2 lines, ~16 characters) in the 3D visual. Pick the
  type that fits: one object (coin with `label`, `metal`, optional `stamp`
  and `cross`), one striking number or price (`3d_text`), or 2-5 real values
  (`3d_bars`, real data with a checked source). If a video has a second
  strong moment (e.g. the payoff), you may use one more 3D scene, but at
  most 2 per video. If Blender fails, change scene 1 to a `title` visual and
  say so in the report. Every scene has a `visual`;
  use at least one `line` or `bars` chart per video, and vary the types.
- Every number on screen must be real and checked on the web (official
  statistics like BLS, FRED, company reports, Wikipedia with sources). Put the
  source in the visual's `source` field. Never invent data points; if you can't
  find data, use a `statement` instead of a chart.
- Visual text is short: up to ~18 characters per line, 2-3 lines.
- A video takes about 4 minutes in Manim plus ~20-25 minutes per 3D scene.
  Render the videos one after the other (in the background, check the log).
  Check 3 stills, one of them inside the 3D hook (chart drawn, text
  not cut off at the edges, captions readable).

The old image format (`python -m autopilot.render`, AI images from FLUX)
stays available; use it only if Master asks for it. Notes on it:

Images come from FLUX 3.1 Fast (api.bfl.ai, about $0.015 each; the key is a
network secret, header `x-key`, on the cloud environment). If the log says
`FLUX unavailable` (no credit, key or host missing), the run falls back to
free Pollinations; say so in the report. Pollinations is rate limited (one
image every ~45 s, retries on 402), so a fallback video takes 10-30 minutes. Run renders in the background and check
the log; do not start them in parallel (it only hits the limit harder). If an
image keeps failing, wait and retry; never ship placeholder (`--offline`)
images. Check `output/<id>.json`: `monetizable_length` must be true. Look at
2-3 stills (`ffmpeg -ss <t> -i x.mp4 -frames:v 1 x.jpg`) to catch broken
images or captions.

## 3b. Grandma video (third video of the day)

Master's own format "Would you eat this at Grandma's?" (white background, two
dishes per round, calm voice) is posted on the same account. Make one per day:

```
python -m autopilot.grandma --next --out output
```
`--next` takes the next `new` round from `grandma_rounds` in the idea queue
(seasonal rounds with the soonest `expires` first), writes
`scripts/grandma/<id>.json`, marks the round `in_progress` and, after a
successful render, `used`. Dish images are cached in `cache/dishes/`; FLUX is
used first (square images), Pollinations as fallback. Start it after the three
chart renders, not in parallel. Check 2 stills (dishes visible, white
background, labels readable) and `monetizable_length: true`. If the queue has
no new round, skip it and say so in the report.

## 4. Deliver

- Copy each `output/<id>.mp4` and `output/<id>.json` to
  `/mnt/project-files/tiktok-autopilot/videos/<YYYY-MM-DD>/`, and write
  `captions.txt` there (file name, then the caption with hashtags, per video,
  plus the reminder to switch on "AI-generated content" when posting).
- If the Mac is reachable (`device_commit_files`), also copy them to
  `/Users/lenn.art/Movies/TikTok-Videos/<YYYY-MM-DD>/`.
- Commit the new scripts (not the MP4s) and push your branch.
- Posting (automatic, via the Buffer API): once the videos passed the
  checks, run
  `.venv/bin/python -m autopilot.post output/<id1>.json output/<id2>.json output/<id3>.json --times 12:00,18:00,21:00`
  and for the Grandma video
  `.venv/bin/python -m autopilot.post output/<grandma-id>.json --times 15:00`
  It uploads each MP4 to Buffer and schedules it on the TikTok channel with
  caption, hashtags and the AI-generated label at the given Berlin times
  (a time already past is posted right away). Keep at least 2 hours between
  posts; if the run finishes late, push the remaining times later in the
  evening (latest 22:30) instead of posting several at once. The key is a
  network secret on the cloud environment (api.buffer.com and
  uploads.buffer.com), so nothing has to be exported. If posting fails with
  401/403, say in the report that the Buffer key is missing or invalid; the
  files are still delivered. Never post a video twice: write the returned
  post ids into `posted.json` in the day's videos folder and skip ids already
  listed there.
- Warm-up gate: `autopilot.post` refuses to post (exit code 3, "NOT POSTED")
  while every published video still has 0 views, because TikTok is then
  keeping the account out of all feeds and more API posts make it worse. In
  that case do not retry and do not use `--force`; the files in the videos
  folder and on the Mac are for Master to post by hand in the TikTok app.
  Say so at the top of the report, with the current numbers from
  `.venv/bin/python -m autopilot.post --stats`. Once a hand-posted video has
  views, the gate opens again by itself.

## 5. Report

One short message in German: the titles (including the Grandma round), durations, where the files are,
and anything that failed.
