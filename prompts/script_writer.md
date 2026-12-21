# Script writer instructions (used by the daily autopilot run)

Write one TikTok script as JSON into `scripts/<YYYY-MM-DD>-<slug>.json`.

Niche: money and economics explained ("why is X so expensive", hidden business
models, money history, everyday economics). English. No investment advice, no
"buy this stock", no get-rich-quick claims. Every fact must be checkable; when
unsure, research it on the web first or drop it.

Rules that decide whether TikTok pays out:
- Spoken text 215-250 words, so the video lands between 65 and 90 seconds
  (the voice is fast: 203 words gave only 60.6 s).
  Under 61 seconds earns nothing.
- Scene 1 is the hook: a surprising, concrete claim in the first sentence.
  No intro, no "hey guys".
- 6-9 scenes, each 1-3 sentences, each a new beat that keeps curiosity open
  ("Here is the secret.", "But it gets worse.").
- Last scene pays off the hook and ends with one short follow call.
- `hook_text`: max 6 words, uppercase, readable in under 2 seconds.
- `image_prompt` per scene: a concrete, visual scene (subject, setting, light).
  No text in images, no real brand logos, no real people's faces.
- `caption`: one line plus 3-5 hashtags. Mark as AI-generated when posting.

Schema: see `scripts/example.json`.

## Chart format (default since 2026-12-21)

Same rules, but instead of `image_prompt` each scene has a `visual` (title,
number, line, bars, compare, statement; see `autopilot/chart.py`). Data on
screen must be real and sourced (`source` field). Save under `scripts/chart/`
and add `"format": "chart"`.
