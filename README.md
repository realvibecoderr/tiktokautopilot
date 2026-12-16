# tiktok-autopilot

Faceless TikTok content factory: script JSON -> narrated, captioned 9:16 video.

```
pip install -r requirements.txt
python -m autopilot.render scripts/example.json            # real voice + AI images
python -m autopilot.render scripts/example.json --offline  # pipeline test, no network
```

Needs ffmpeg with libass. Network hosts: `speech.platform.bing.com` (voice),
`image.pollinations.ai` (images).

Output: `output/<id>.mp4` plus `output/<id>.json` (caption, hashtags, duration,
whether it is long enough for Creator Rewards).

Daily flow (planned): Claude picks a topic and writes a script following
`prompts/script_writer.md` -> render -> post via the Buffer API -> read stats
and adjust topics.
