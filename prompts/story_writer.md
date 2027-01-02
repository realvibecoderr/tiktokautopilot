# Story videos (third format, not part of the daily run yet)

Two silent videos above each other, a deep AI voice tells an invented story with
twists, large captions carry it. Master liked the first test video (2027-01-02).
The cutting, voice, captions, music and sounds come from
[api-cut](https://github.com/realvibecoderr/api-cut) (private repo).

**Not decided yet: which TikTok account these go to.** The current account is a
fact-checked money explainer, invented stories do not fit there. Until Master
decides, never post a story video. `autopilot.post` leaves them out of
`--waiting` and skips them unless `--story` is given.

## Setup

api-cut gets its own Python environment (PyTorch and two speech models, more than 10 GB of disk):

```
git clone https://github.com/realvibecoderr/api-cut ../api-cut
uv venv --python 3.12 .venv-apicut
uv pip install --python .venv-apicut/bin/python '../api-cut[voice]'
export HF_HUB_DISABLE_XET=1
```

Needed: access to the api-cut repo, the hosts `huggingface.co`,
`us.aws.cdn.hf.co` and `assets.mixkit.co`, about 8 GB of free memory. Do not
render anything else at the same time.

## Write the story

One JSON in `scripts/story/<YYYY-MM-DD>-<slug>.json`, example:
`scripts/story/2027-01-02-the-floor-that-does-not-exist.json`.

- English, 190 to 260 spoken words, so the video is longer than 61 seconds.
- First sentence: something impossible or dangerous that already happened. No
  introduction.
- First person, short spoken sentences. Every paragraph changes the situation.
- At least three turns. Each one must make an earlier detail mean something
  new, so plant those details early. Read it once more from the end and check
  that it holds together.
- End at the worst moment, in one line that makes people replay or comment.
- Entirely invented: no real people, companies or cases, nothing copied from
  Reddit or other videos. No gore, no sexual content, no self-harm. The caption
  says that it is fiction.
- `*word*` makes a word big and red: one or two per paragraph, the word that
  carries the punch. Sounds stand right before the word they hit: `[boom]`
  `[knock]` `[heartbeat]` `[whoosh]` `[riser]` `[static]`. `[pause]` holds the
  voice, use it at most twice.

## Pictures

- `top`: 6 to 8 clips that fit the story, names from `footage/sources.json`.
  They are cut into shots of about 6 seconds and mixed.
- New clips: only from Mixkit, and only when the clip's own page says "Mixkit
  Stock Video Free License". The "Restricted License" forbids commercial use;
  both kinds are in the same categories. Open the pages one by one, the site
  blocks fast access for a few minutes.
- `bottom`: leave it out. Every story then gets its own new marble run
  (`autopilot/marbles.py`). Never use other people's gameplay or videos: TikTok
  pays for originality, and the rights are missing.

## Render and check

```
python -m autopilot.story scripts/story/<file>.json --check
python -m autopilot.story scripts/story/<file>.json --out output
```

Look at 3 stills (captions readable, both halves filled) and check that
`monetizable_length` is true. Deliver to
`/mnt/project-files/tiktok-autopilot/story-videos/<YYYY-MM-DD>/`, not to
`videos/`, which holds the videos waiting to be posted.
