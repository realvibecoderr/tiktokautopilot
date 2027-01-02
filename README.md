# tiktok-autopilot

Faceless TikTok content factory: script JSON -> narrated, captioned 9:16 video.

```
pip install -r requirements.txt
python -m autopilot.render scripts/example.json            # real voice + AI images
python -m autopilot.render scripts/example.json --offline  # pipeline test, no network
```

Needs ffmpeg with libass. Network hosts: `speech.platform.bing.com` (voice),
`api.bfl.ai` + `*.bfl.ai` (FLUX 3.1 Fast images, key in header `x-key` or env
`BFL_API_KEY`), `image.pollinations.ai` (free fallback when FLUX has no key or
credit; one image per ~45 s, `POLLINATIONS_API_KEY` lifts the limit).
`IMAGE_PROVIDER=pollinations` skips FLUX. Fetched images are cached in `output/.image-cache/`.

Output: `output/<id>.mp4` plus `output/<id>.json` (caption, hashtags, duration,
whether it is long enough for Creator Rewards).

Daily flow (planned): Claude picks a topic and writes a script following
`prompts/script_writer.md` -> render -> post via the Buffer API -> read stats
and adjust topics.

Idea queue: a recurring scout run (`prompts/idea_scout.md`) researches new
low-cost topics and writes them to `ideas/backlog.json` (live copy in the
project files at `tiktok-autopilot/ideas/backlog.json`). The video run should
take the highest-scored `new` topic, set it to `in_progress`, and to `used`
once the video exists.

Grandma format ("Would you eat this at Grandma's?"): minimalist white-screen
video, two dishes per round, calm voice. `python -m autopilot.grandma --next`
takes the next round from the idea queue and renders it; the daily run posts
at most one per day, next to one chart video (one post per day in total).

Story format: two videos above each other, AI voice, invented story with twists.
`python -m autopilot.story scripts/story/<id>.json`, cut by
[api-cut](https://github.com/realvibecoderr/api-cut). The lower half is a marble
run made from scratch (`autopilot/marbles.py`). Setup and rules:
`prompts/story_writer.md`. Not part of the daily run, and `autopilot.post` skips
these videos unless `--story` is given.
