# Daily autopilot run (2 explainer videos + 1 Grandma video per day)

Run this once per day. Goal: at least two finished, monetizable videos
(65-90 s) for the finance/economics explainer account, posted to TikTok
automatically. Do it all without asking questions; report the result at the end.

## 1. Get the latest code

```
git fetch origin
git log --oneline -1 origin/main
```
If `autopilot/render.py` on your branch has no `fetch_bfl`, the
latest pipeline is not merged into `main` yet: `git merge --no-edit
origin/claude/project-thread-sw7fwb`.

Then: `pip install -r requirements.txt` and
`export SSL_CERT_FILE=~/.ccr/ca-bundle.crt` (edge-tts needs it behind the proxy).

## 2. Pick two new topics

- Idea queue: `/mnt/project-files/tiktok-autopilot/ideas/backlog.json`
  (field `topics`, filled twice a day by the idea scout, see
  `prompts/idea_scout.md`). Read it fresh right before you change it. Take the
  two `status: "new"` topics with the highest `score`; on a tie prefer
  `timely` ones with the nearest `expires`. Set them to `"in_progress"` now and
  to `"used"` after rendering (add `"video_id"`). Never delete entries.
- If the queue is missing or empty: choose topics yourself. Never repeat a
  topic: check every file name under `scripts/` on all remote branches
  (`git ls-tree -r --name-only origin/<branch> scripts/` for each
  `git branch -r`) and the queue's used entries.
- Niche and rules: `prompts/script_writer.md`. Use the idea's `hook`, `beats`
  and `sources` as the outline. Check facts on the web when unsure; drop a
  claim rather than guess.

## 3. Write and render

Write `scripts/<YYYY-MM-DD>-<slug>.json` for each video (schema:
`scripts/example.json`), check 215-250 spoken words, then render:

```
python -m autopilot.render scripts/<file>.json --out output
```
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
used first (square images), Pollinations as fallback. Start it after the two
explainer renders, not in parallel. Check 2 stills (dishes visible, white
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
- Posting (automatic, via the Buffer API): once both videos passed the
  checks, run
  `python -m autopilot.post output/<id1>.json output/<id2>.json`
  and for the Grandma video
  `python -m autopilot.post output/<grandma-id>.json --times 15:00`
  It uploads each MP4 to Buffer and schedules it on the TikTok channel with
  caption, hashtags and the AI-generated label: video 1 at 18:00, video 2 at
  21:00 (Berlin; a time already past is posted right away). The key is a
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
  `python -m autopilot.post --stats`. Once a hand-posted video has views,
  the gate opens again by itself.

## 5. Report

One short message in German: the titles (including the Grandma round), durations, where the files are,
and anything that failed.
