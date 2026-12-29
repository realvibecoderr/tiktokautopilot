# Idea scout instructions (used by the recurring scout run)

Videos are made in the chart format (Manim) with a 3D hook scene rendered in
Blender (`autopilot/blender3d.py`). Master likes the 3D look best, so look
for ideas and viral references that suit it.

Goal: keep a queue of fresh, cheap-to-make TikTok ideas that the daily video
run can turn into videos. "Low-cost" means the video can be made entirely with
the free stack in this repo (script -> edge-tts voice -> free AI/stock images
-> ffmpeg). No paid tools, no filming, no real people on camera.

Shared queue: `/mnt/project-files/tiktok-autopilot/ideas/backlog.json`
(mirror in the repo at `ideas/backlog.json`). Read it fresh before writing;
other runs write to it too.

## Each run

1. Read the queue and `prompts/script_writer.md` (niche and rules).
   Also list `/mnt/project-files/tiktok-autopilot/scripts/` and
   `test-videos/` so you never repeat a topic that was already made.
2. Research what is working right now (use web search, several queries in one
   go):
   - Current money/economy news people talk about this week (price jumps,
     company scandals, new laws, records, seasonal spending).
   - Seasonal hooks for the next 2-3 weeks (holidays, tax dates, sales events).
   - Formats that go viral for faceless "why is X so expensive / hidden
     business model / money history" accounts.
   - New low-cost faceless formats that work on TikTok now and that our free
     stack could produce.
   - **3D animation (Master's preferred look since 2026-12-21).** Search
     specifically for viral faceless videos made with 3D renders / Blender
     (e.g. "3D animation money explained tiktok", "blender finance short",
     "3D coin / product / object explainer viral"): which objects, camera
     moves and hooks get views. Note what works in `formats` (example links).
     Prefer topics whose hook is one physical object or one number that looks
     great in 3D: a coin, a bill, a product (bottle, can, ring, ink cartridge),
     a price tag, a stack/pile, or 2-5 values to compare as 3D columns.
3. Add 6-10 new topic ideas to `topics` with `status: "new"`. Each must be
   - in the niche, in English, fact-checkable (put 1-2 source URLs in
     `sources`), no investment advice;
   - good for 65-90 seconds (enough story beats);
   - built around a hook with a surprising, concrete claim.
   Score each 1-10 (`score`) for viral potential: curiosity gap, how many
   people it touches, timeliness. Also rate `fit_3d` 0-3 (how well the hook
   works as a 3D scene, 3 = one iconic object or number) and propose
   `scene_3d`: a ready `visual` for `autopilot/blender3d.py` (types `3d_coin`,
   `3d_text`, `3d_bars`, see its docstring; real numbers only, with source).
   Aim for at least half of the new ideas with `fit_3d` >= 2. Put timely ones in with `expires` (date
   after which the idea is stale).
4. If you find a promising new low-cost format, add it to `formats` (name,
   why it works, example link, what our pipeline would need). Do not change
   the pipeline yourself.
5. Format "Would you eat this at Grandma's?" (see `formats`): add 1-2 new
   rounds to `grandma_rounds` (the daily run makes at most one per day, so keep at least 5
   `new` rounds waiting), each `{"id", "theme", "pairs": [[dish, dish] x10],
   "status": "new", "added_at", "expires"}` (`expires` only for seasonal
   themes, e.g. Christmas -> Dec 26; the video run takes those first). Each pair = one questionable retro dish vs one
   comfort dish, named so an image model can draw it. Never reuse a dish from
   an earlier round. Rotate themes (holidays, German/Polish/Italian grandma,
   70s party food, school lunch, war-time recipes).
6. Housekeeping: set `status: "stale"` on new ideas past `expires`. Never
   delete entries and never touch entries with status `used` or `in_progress`
   (the video run sets those).
7. Write the file back (valid JSON, 2-space indent), update `updated_at`, and
   append a short line to `ideas/scout_log.md`: date, how many ideas added,
   top pick.

## Topic entry schema

```json
{
  "id": "2026-12-19-gift-card-breakage",
  "title": "Why stores love when you forget your gift card",
  "hook": "STORES MAKE BILLIONS FROM FORGOTTEN GIFT CARDS",
  "angle": "1-2 sentences: the surprising story and payoff",
  "beats": ["5-8 short story beats for the script writer"],
  "sources": ["https://..."],
  "score": 8,
  "fit_3d": 2,
  "scene_3d": {"type": "3d_text", "text": "$1B+", "metal": "gold",
               "title": "FORGOTTEN\nGIFT CARDS"},
  "timely": false,
  "expires": null,
  "status": "new",
  "added_at": "2026-12-19"
}
```

Status flow: `new` -> `in_progress` -> `used` (video run), or `stale` (scout).
