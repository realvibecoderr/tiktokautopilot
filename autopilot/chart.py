"""Render a data explainer ("chart format") with Manim: animated charts and
numbers instead of AI images, voice-over by edge-tts, burned-in captions.

Usage:
    python -m autopilot.chart scripts/<file>.json [--out output] [--offline]

The script JSON has the same fields as for autopilot.render (id, title,
caption, hashtags, scenes[].text) plus "format": "chart" and, per scene,
a "visual" object instead of "image_prompt". Visual types:

  title      {"top": "A Coke cost", "big": "5 cents", "bottom": "for 73 years."}
  number     {"from": 0, "to": 1.5, "decimals": 1, "prefix": "$", "suffix": "B",
              "label": "spent on ads in 2023"}
  line       {"series": [{"name": "Coke", "color": "red", "points": [[1886, 5], ...]}],
              "y_suffix": "¢", "x_ticks": [1886, 1920, 1959], "y_ticks": [5, 10, 15],
              "y_max": 16, "counter": true, "gap_label": "~3x"}
  bars       {"items": [{"label": "Ink", "value": 2700, "color": "red"}, ...],
              "prefix": "$", "suffix": "/L"}
  compare    {"left": {"label": "1959", "value": "5¢"},
              "right": {"label": "today", "value": "$2.49", "color": "red"}}
  statement  {"lines": ["The machines", "only took", "NICKELS."], "highlight": 2}

  3d_coin / 3d_text / 3d_bars   3D hook scenes rendered in Blender, see
             autopilot/blender3d.py (Master's preferred look for scene 1).

Every visual may carry "source": "BLS CPI-U" (shown small under the chart),
and "color" (accent). Colors: red, gold, green, blue, white, grey or "#hex".
Each scene's animation is stretched to the length of its narration.
"""
from __future__ import annotations

import argparse
import json
import tempfile
from pathlib import Path

from manim import (DOWN, LEFT, ORIGIN, RIGHT, UP, Axes, Create, DoubleArrow, Dot,
                   FadeIn, FadeOut, GrowFromCenter, GrowFromEdge, Line, Rectangle,
                   Scene, Text, ValueTracker, VGroup, VMobject, Write, always_redraw,
                   linear, smooth, tempconfig)

from . import blender3d
from .render import (MIN_SECONDS, DEFAULT_VOICE, Word, build_ass, narrate,
                     probe_duration, run)

W, H, FPS = 1080, 1920, 30
BG = "#0E0F13"
FONT = "Inter"
COLORS = {"red": "#E4002B", "gold": "#F5C542", "green": "#2ECC71",
          "blue": "#3FA9F5", "white": "#FFFFFF", "grey": "#8A8F98"}
GREY = COLORS["grey"]
# Visuals live between y=+6.8 and y=-3.3 (frame is 9 x 16 units). The band
# below holds the captions; the bottom ~4 units stay free for TikTok's UI.
CAPTION_Y = 0.76


def col(name: str | None, default: str = "gold") -> str:
    name = name or default
    return COLORS.get(name, name)


def T(s: str, size: float, color: str = "#FFFFFF", bold: bool = True) -> Text:
    return Text(str(s), font=FONT, font_size=size, color=color,
                weight="BOLD" if bold else "NORMAL")


def fit(m, max_w: float = 8.2):
    if m.width > max_w:
        m.scale_to_fit_width(max_w)
    return m


def fmt(v: float, decimals: int) -> str:
    return f"{v:,.{decimals}f}"


class ChartScene(Scene):
    """One script scene: builds its visual and plays it over `dur` seconds."""

    def __init__(self, visual: dict, dur: float, last: bool, **kw):
        self.visual, self.dur, self.last = visual, dur, last
        super().__init__(**kw)

    # time budget: intro, main motion, hold, fade out
    def construct(self):
        v = self.visual
        kind = v.get("type", "statement")
        self.used = 0.0
        getattr(self, f"v_{kind}")(v)
        if v.get("source"):
            src = T(f"Source: {v['source']}", 22, GREY, bold=False).move_to(DOWN * 3.6)
            self.add(src)
        fade = 0 if self.last else 0.3
        hold = max(0.0, self.dur - self.used - fade)
        if hold:  # slow push-in so the frame never sits completely still
            self.play(VGroup(*[m for m in self.mobjects if isinstance(m, VMobject)]).animate(rate_func=linear).scale(1.03), run_time=hold)
        if fade:
            self.play(*[FadeOut(m) for m in self.mobjects], run_time=fade)

    def p(self, *anims, t: float):
        t = max(0.1, t)
        self.play(*anims, run_time=t)
        self.used += t

    def share(self, frac: float, lo: float = 0.3, hi: float = 99) -> float:
        return min(hi, max(lo, (self.dur - 0.3) * frac))

    # ------------------------------------------------------------ templates
    def v_title(self, v):
        acc = col(v.get("color"), "red")
        parts = []
        if v.get("top"):
            parts.append(fit(T(v["top"], 70)))
        big = fit(T(v["big"], 160, acc))
        parts.append(big)
        if v.get("bottom"):
            parts.append(fit(T(v["bottom"], 70)))
        g = VGroup(*parts).arrange(DOWN, buff=0.4).move_to(UP * 2.2)
        step = self.share(0.12, hi=0.5)
        for m in parts:
            self.p(GrowFromCenter(m) if m is big else FadeIn(m, shift=UP * 0.3), t=step)

    def v_statement(self, v):
        lines = v["lines"]
        hi = v.get("highlight", len(lines) - 1)
        acc = col(v.get("color"), "gold")
        ms = [fit(T(l, 96 if i == hi else 76, acc if i == hi else "#FFFFFF"))
              for i, l in enumerate(lines)]
        VGroup(*ms).arrange(DOWN, buff=0.45).move_to(UP * 2.0)
        step = self.share(0.5 / len(ms), hi=0.7)
        for m in ms:
            self.p(FadeIn(m, shift=UP * 0.4), t=step)

    def v_number(self, v):
        acc = col(v.get("color"), "gold")
        a, b = float(v.get("from", 0)), float(v["to"])
        d = int(v.get("decimals", 0))
        pre, suf = v.get("prefix", ""), v.get("suffix", "")
        tr = ValueTracker(a)
        num = always_redraw(lambda: fit(T(f"{pre}{fmt(tr.get_value(), d)}{suf}", 170, acc))
                            .move_to(UP * 2.6))
        label = fit(T(v.get("label", ""), 58, bold=False)).move_to(UP * 0.4)
        if a == b:  # nothing to count: just pop the number in
            self.p(GrowFromCenter(num.copy().clear_updaters()), t=0.5)
            self.remove(*self.mobjects)
            self.add(num)
            self.p(FadeIn(label, shift=UP * 0.3), t=0.4)
            return
        self.add(num)
        self.p(FadeIn(label, shift=UP * 0.3), t=self.share(0.08, hi=0.5))
        self.p(tr.animate(rate_func=smooth).set_value(b), t=self.share(0.45, lo=0.8, hi=4))

    def v_compare(self, v):
        L, R = v["left"], v["right"]
        def side(d, default):
            return VGroup(fit(T(d["value"], 120, col(d.get("color"), default)), 4.0),
                          fit(T(d["label"], 48, bold=False), 4.0)).arrange(DOWN, buff=0.35)
        l, r = side(L, "white"), side(R, "red")
        vs = T(v.get("vs", "vs"), 44, GREY, bold=False)
        fit(VGroup(l, vs, r).arrange(RIGHT, buff=0.5)).move_to(UP * 2.0)
        step = self.share(0.15, hi=0.7)
        self.p(FadeIn(l, shift=RIGHT * 0.3), t=step)
        self.p(FadeIn(vs), t=0.25)
        self.p(GrowFromCenter(r), t=step)

    def v_bars(self, v):
        items = v["items"]
        pre, suf = v.get("prefix", ""), v.get("suffix", "")
        d = int(v.get("decimals", 0))
        vmax = max(float(i["value"]) for i in items)
        n = len(items)
        top, bottom = 6.0, -2.8
        row = (top - bottom) / n
        bar_h = min(1.1, row * 0.55)
        x0, maxw = -3.9, 5.6
        title = None
        if v.get("title"):
            title = fit(T(v["title"], 56)).move_to(UP * 6.6)
            self.p(FadeIn(title), t=0.3)
        rows = []
        for k, it in enumerate(items):
            y = top - row * (k + 0.5)
            w = max(0.05, maxw * float(it["value"]) / vmax)
            bar = Rectangle(width=w, height=bar_h, fill_opacity=1, stroke_width=0,
                            fill_color=col(it.get("color"), "gold"))
            bar.move_to([x0 + w / 2, y - 0.1, 0])
            lab = fit(T(it["label"], 38, bold=False), 7.5).next_to(bar, UP, buff=0.12).align_to(bar, LEFT)
            val = T(f"{pre}{fmt(float(it['value']), d)}{suf}", 40)
            if bar.width + val.width + 0.3 < 8.3:
                val.next_to(bar, RIGHT, buff=0.2)
            else:
                val.set_color(BG).move_to(bar).align_to(bar, RIGHT).shift(LEFT * 0.2)
            rows.append((bar, lab, val))
        step = self.share(0.6 / n, hi=1.2)
        for bar, lab, val in rows:
            self.p(GrowFromEdge(bar, LEFT), FadeIn(lab), t=step)
            self.add(val)

    def v_line(self, v):
        series = v["series"]
        xs = [p[0] for s in series for p in s["points"]]
        ys = [p[1] for s in series for p in s["points"]]
        x_min, x_max = min(xs), max(xs)
        y_max = v.get("y_max", max(ys) * 1.1)
        y_min = v.get("y_min", 0)
        pre, suf = v.get("y_prefix", ""), v.get("y_suffix", "")
        ax = Axes(x_range=[x_min, x_max, (x_max - x_min) / 4],
                  y_range=[y_min, y_max, (y_max - y_min) / 4],
                  x_length=6.2, y_length=6.2,
                  axis_config={"color": GREY, "stroke_width": 3, "include_tip": False,
                               "include_ticks": False}).move_to(
                      UP * 0.45 + (LEFT * 0.45 if v.get("gap_label") else RIGHT * 0.2))
        xt = VGroup(*[T(str(x), 26, GREY, bold=False).next_to(ax.c2p(x, y_min), DOWN, buff=0.18)
                      for x in v.get("x_ticks", [x_min, x_max])])
        yt = VGroup(*[T(f"{pre}{y:g}{suf}", 26, GREY, bold=False).next_to(ax.c2p(x_min, y), LEFT, buff=0.15)
                      for y in v.get("y_ticks", [])])
        leg = VGroup(*[VGroup(Line(ORIGIN, RIGHT * 0.6, color=col(s.get("color"), "gold"), stroke_width=8),
                              T(s["name"], 30, bold=False)).arrange(RIGHT, buff=0.25)
                       for s in series]).arrange(DOWN, aligned_edge=LEFT, buff=0.18)
        leg.next_to(ax, UP, buff=0.3).align_to(ax, LEFT).shift(RIGHT * 0.5)
        self.p(Create(ax), FadeIn(xt), FadeIn(yt), FadeIn(leg), t=self.share(0.1, hi=0.8))

        t = ValueTracker(x_min)

        def interp(pts, x):
            for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
                if x0 <= x <= x1:
                    return y0 + (y1 - y0) * (x - x0) / (x1 - x0 or 1)
            return pts[-1][1]

        def make_curve(s):
            pts = sorted(s["points"])
            c = col(s.get("color"), "gold")
            def draw():
                end = t.get_value()
                seg = [p for p in pts if p[0] < end] + [[end, interp(pts, end)]]
                if end <= pts[0][0] or len(seg) < 2:
                    return VMobject()
                m = VMobject(color=c, stroke_width=8)
                m.set_points_as_corners([ax.c2p(x, y) for x, y in seg])
                return m
            return always_redraw(draw), always_redraw(
                lambda: Dot(ax.c2p(min(t.get_value(), pts[-1][0]), interp(pts, t.get_value())),
                            radius=0.11, color=c))

        for s in series:
            self.add(*make_curve(s))
        if v.get("counter", True):
            self.add(always_redraw(lambda: T(str(int(round(t.get_value()))), 84)
                                   .next_to(leg, UP, buff=0.35).align_to(ax, RIGHT)))
        self.p(t.animate(rate_func=linear).set_value(x_max), t=self.share(0.6, lo=1.5, hi=7))

        if v.get("gap_label") and len(series) >= 2:
            a = interp(sorted(series[0]["points"]), x_max)
            b = interp(sorted(series[1]["points"]), x_max)
            arr = DoubleArrow(ax.c2p(x_max, a), ax.c2p(x_max, b), buff=0, color="#FFFFFF",
                              stroke_width=4, tip_length=0.2).shift(RIGHT * 0.3)
            lab = T(v["gap_label"], 44, col(v.get("color"), "gold")).next_to(arr, RIGHT, buff=0.1)
            self.p(GrowFromCenter(arr), FadeIn(lab), t=0.5)


def render_scene(visual: dict, dur: float, last: bool, work: Path, idx: int) -> Path:
    with tempconfig({"pixel_width": W, "pixel_height": H, "frame_width": 9,
                     "frame_height": 16, "frame_rate": FPS, "background_color": BG,
                     "media_dir": str(work / "manim"), "output_file": f"scene{idx:02d}",
                     "disable_caching": True, "verbosity": "WARNING",
                     "progress_bar": "none"}):
        sc = ChartScene(visual, dur, last)
        sc.render()
        return Path(sc.renderer.file_writer.movie_file_path)


def render(script_path: Path, out_dir: Path, offline: bool = False) -> Path:
    script = json.loads(script_path.read_text(encoding="utf-8"))
    vid = script["id"]
    voice = script.get("voice", DEFAULT_VOICE)
    rate = script.get("rate", "+8%")
    out_dir.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        clips, all_words, t0 = [], [], 0.0
        n = len(script["scenes"])
        # all voices first: if the voice service stays down, fail before the slow 3D render
        voices = [narrate(s["text"], voice, rate, work, i, offline)
                  for i, s in enumerate(script["scenes"])]
        for i, scene in enumerate(script["scenes"]):
            print(f"[{vid}] scene {i + 1}/{n}")
            wav, words, dur = voices[i]
            if scene["visual"].get("type") in blender3d.TYPES:
                silent = blender3d.render_clip(scene["visual"], dur, work / f"3d{i:02d}.mp4")
            else:
                silent = render_scene(scene["visual"], dur, i == n - 1, work, i)
            clip = work / f"scene{i:02d}.mp4"
            run(["ffmpeg", "-y", "-i", str(silent), "-i", str(wav), "-map", "0:v", "-map", "1:a",
                 "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p",
                 "-r", str(FPS), "-c:a", "aac", "-b:a", "160k", "-ar", "44100", "-ac", "2",
                 "-t", f"{dur:.3f}", str(clip)])
            clips.append(clip)
            all_words += [Word(w.text, w.start + t0, w.end + t0) for w in words]
            t0 += probe_duration(clip)

        concat = work / "concat.txt"
        concat.write_text("".join(f"file '{c}'\n" for c in clips))
        joined = work / "joined.mp4"
        run(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(concat), "-c", "copy", str(joined)])

        ass = work / "captions.ass"
        build_ass(all_words, "", ass)  # the first scene already shows the hook
        txt = ass.read_text(encoding="utf-8")
        txt = txt.replace(f"\\pos({W // 2},{int(H * 0.62)})", f"\\pos({W // 2},{int(H * CAPTION_Y)})")
        txt = txt.replace("Style: Cap,DejaVu Sans,86", "Style: Cap,DejaVu Sans,70")
        ass.write_text(txt, encoding="utf-8")
        final = out_dir / f"{vid}.mp4"
        run(["ffmpeg", "-y", "-i", str(joined), "-vf", f"ass={ass}",
             "-c:v", "libx264", "-preset", "medium", "-crf", "20",
             "-c:a", "copy", "-movflags", "+faststart", str(final)])

    duration = probe_duration(final)
    meta = {
        "id": vid,
        "title": script.get("title", ""),
        "caption": script.get("caption", ""),
        "hashtags": script.get("hashtags", []),
        "duration": round(duration, 1),
        "monetizable_length": duration >= MIN_SECONDS,
        "ai_generated": True,
        "format": "chart",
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
    ap.add_argument("--offline", action="store_true", help="silent placeholder voice, for layout tests")
    args = ap.parse_args()
    for s in args.scripts:
        render(s, args.out, args.offline)


if __name__ == "__main__":
    main()
