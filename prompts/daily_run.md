# Daily autopilot run (at least 2 videos per day)

Run this once per day. Goal: at least two finished, monetizable videos
(65-90 s) for the finance/economics explainer account, delivered where Master
can post them. Do it all without asking questions; report the result at the end.

## 1. Get the latest code

```
git fetch origin
git log --oneline -1 origin/main
```
If `autopilot/render.py` on your branch has no `POLLINATIONS_API_KEY`, the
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
`scripts/example.json`), check 190-230 spoken words, then render:

```
python -m autopilot.render scripts/<file>.json --out output
```
Free Pollinations images are rate limited (one image every ~45 s, retries on
402), so a video takes 10-30 minutes. Run renders in the background and check
the log; do not start them in parallel (it only hits the limit harder). If an
image keeps failing, wait and retry; never ship placeholder (`--offline`)
images. Check `output/<id>.json`: `monetizable_length` must be true. Look at
2-3 stills (`ffmpeg -ss <t> -i x.mp4 -frames:v 1 x.jpg`) to catch broken
images or captions.

## 4. Deliver

- Copy each `output/<id>.mp4` and `output/<id>.json` to
  `/mnt/project-files/tiktok-autopilot/videos/<YYYY-MM-DD>/`, and write
  `captions.txt` there (file name, then the caption with hashtags, per video,
  plus the reminder to switch on "AI-generated content" when posting).
- If the Mac is reachable (`device_commit_files`), also copy them to
  `/Users/lenn.art/Movies/TikTok-Videos/<YYYY-MM-DD>/`.
- Commit the new scripts (not the MP4s) and push your branch.
- Posting: automatic posting via Buffer is not set up yet (no login in the
  browser, no API host). Once it is, post each video as soon as it is ready.

## 5. Report

One short message in German: the two titles, durations, where the files are,
and anything that failed.
