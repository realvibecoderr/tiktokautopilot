"""3D hook scenes rendered with Blender (Cycles, CPU) for the chart format.

Two halves live in this file:
  * render_clip(): called by autopilot.chart (Manim venv). It runs this file
    with the Blender Python (`bpy` from PyPI, needs Python 3.11) in a
    subprocess and turns the frames into a silent 1080x1920 clip.
  * the `__main__` part: runs inside the Blender Python and builds the scene.

Setup (once per run):
    python3.11 -m venv .venv-bpy && .venv-bpy/bin/pip install bpy
The path can be changed with BLENDER_PY.

Visual types (use in a scene's "visual", usually scene 1 as the hook):
  3d_coin  {"label": "1¢", "back": "ONE CENT", "metal": "copper",
            "stamp": true, "cross": true, "title": "WHY AMERICA\\nKILLED THE PENNY"}
           A coin on a dark floor; optional press that stamps it, it flips up
           and spins; optional red X, then the coin vanishes and the title pops in.
  3d_text  {"text": "$2.49", "metal": "gold", "title": "THE PRICE\\nOF A COKE"}
           Big metallic 3D text drops onto the floor, the camera circles it,
           the title pops in above it.
  3d_bars  {"items": [{"label": "1959", "value": 5}, {"label": "2024", "value": 249,
            "color": "red"}], "prefix": "", "suffix": "¢", "title": "..."}
           3D columns grow out of the floor with their values on top.
Metals: copper, gold, silver. Colors as in chart.py (red, gold, green, blue,
white, grey). Keep "title" to 2 short lines (~16 characters each).

Render cost (4 CPU cores): ~6-7 s per frame at 720x1280 (upscaled to
1080x1920), so a 7 s hook takes ~20-25 minutes. Clips are capped at
MAX_SECONDS; longer narration just holds the final shot.
"""
from __future__ import annotations

import json
import math
import os
import subprocess
import sys
import tempfile
from pathlib import Path

FPS = 30
RENDER_W, RENDER_H = 720, 1280
OUT_W, OUT_H = 1080, 1920
SAMPLES = 16
MAX_SECONDS = 9.0
DIGIT_FONT = "/usr/share/fonts/opentype/inter/Inter-Bold.otf"
TYPES = {"3d_coin", "3d_text", "3d_bars"}

METALS = {"copper": (1.0, 0.55, 0.32), "gold": (1.0, 0.78, 0.34),
          "silver": (0.85, 0.87, 0.9)}
COLORS = {"red": (0.9, 0.0, 0.03), "gold": (1.0, 0.72, 0.15), "green": (0.1, 0.8, 0.3),
          "blue": (0.15, 0.5, 1.0), "white": (1, 1, 1), "grey": (0.45, 0.47, 0.5)}


def _hex(c):
    if isinstance(c, (list, tuple)):
        return tuple(c)
    if c in COLORS:
        return COLORS[c]
    if c and c.startswith("#") and len(c) == 7:
        return tuple(int(c[i:i + 2], 16) / 255 for i in (1, 3, 5))
    return COLORS["gold"]


# ------------------------------------------------------------ caller side
def blender_python() -> str:
    return os.environ.get("BLENDER_PY", str(Path(".venv-bpy/bin/python").absolute()))


def render_clip(visual: dict, dur: float, out: Path) -> Path:
    """Render `visual` as a silent clip of exactly `dur` seconds."""
    seconds = min(dur, MAX_SECONDS)
    frames = max(30, int(round(seconds * FPS)))
    with tempfile.TemporaryDirectory() as tmp:
        spec = Path(tmp) / "spec.json"
        spec.write_text(json.dumps({"visual": visual, "frames": frames}), encoding="utf-8")
        fdir = Path(tmp) / "frames"
        fdir.mkdir()
        print(f"  blender: {frames} frames ({visual.get('type')}), ~{frames * 6.5 / 60:.0f} min")
        subprocess.run([blender_python(), "-I", str(Path(__file__).resolve()), str(spec), str(fdir)],
                       check=True, stdout=subprocess.DEVNULL)
        hold = max(0.0, dur - frames / FPS)
        vf = f"scale={OUT_W}:{OUT_H}:flags=lanczos"
        if hold > 0.01:
            vf += f",tpad=stop_mode=clone:stop_duration={hold:.3f}"
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-framerate", str(FPS),
                        "-i", str(fdir / "f_%04d.jpg"), "-vf", vf, "-r", str(FPS),
                        "-c:v", "libx264", "-preset", "veryfast", "-crf", "16",
                        "-pix_fmt", "yuv420p", "-t", f"{dur:.3f}", str(out)], check=True)
    return out


# ------------------------------------------------------------ Blender side
def _build_and_render(spec_path: str, frame_dir: str) -> None:
    import bpy  # only available in the Blender Python

    spec = json.loads(Path(spec_path).read_text(encoding="utf-8"))
    v, N = spec["visual"], int(spec["frames"])

    def F(frac: float) -> int:
        return max(1, min(N, int(round(1 + frac * (N - 1)))))

    bpy.ops.wm.read_factory_settings(use_empty=True)
    sc = bpy.context.scene
    sc.render.engine = "CYCLES"
    sc.cycles.device = "CPU"
    sc.cycles.samples = SAMPLES
    sc.cycles.use_denoising = True
    sc.cycles.max_bounces = 6
    sc.render.resolution_x, sc.render.resolution_y = RENDER_W, RENDER_H
    sc.render.fps = FPS
    sc.frame_start, sc.frame_end = 1, N
    sc.render.image_settings.file_format = "JPEG"
    sc.render.image_settings.quality = 92
    sc.render.filepath = str(Path(frame_dir) / "f_####")
    sc.view_settings.view_transform = "AgX"
    sc.view_settings.look = "AgX - Punchy"

    world = bpy.data.worlds.new("W")
    sc.world = world
    world.use_nodes = True
    world.node_tree.nodes["Background"].inputs[0].default_value = (0.01, 0.012, 0.025, 1)

    font = None  # Blender's built-in font reads cleanest in 3D

    def mat(color, metal=0.0, rough=0.4, emit=0.0):
        m = bpy.data.materials.new("m")
        m.use_nodes = True
        b = m.node_tree.nodes["Principled BSDF"]
        b.inputs["Base Color"].default_value = (*color, 1)
        b.inputs["Metallic"].default_value = metal
        b.inputs["Roughness"].default_value = rough
        if emit:
            b.inputs["Emission Color"].default_value = (*color, 1)
            b.inputs["Emission Strength"].default_value = emit
        return m

    def metal(name):
        return mat(METALS.get(name, METALS["gold"]), 1.0, 0.3 if name == "silver" else 0.18)

    def text(body, size, m, loc, rot=(math.radians(90), 0, 0), extrude=0.05):
        bpy.ops.object.text_add(location=loc)
        t = bpy.context.object
        t.data.body = body.replace("\\n", "\n")
        if font:
            t.data.font = font
        t.data.align_x = "CENTER"
        t.data.align_y = "CENTER"
        t.data.size = size
        t.data.extrude = extrude
        t.data.bevel_depth = 0.006 if extrude <= 0.03 else 0.0
        t.data.space_line = 0.9
        t.rotation_euler = rot
        t.data.materials.append(m)
        return t

    def k(obj, path, frame, val, idx=-1):
        if idx >= 0:
            getattr(obj, path)[idx] = val
        else:
            setattr(obj, path, val)
        obj.keyframe_insert(data_path=path, frame=frame, index=idx)

    def pop(obj, start, end, final=1.0):
        mid = start + (end - start) * 0.7
        for i in range(3):
            k(obj, "scale", 1, 0.0, i)
            k(obj, "scale", F(start), 0.0, i)
            k(obj, "scale", F(mid), final * 1.08, i)
            k(obj, "scale", F(end), final, i)

    # floor + lights + camera
    bpy.ops.mesh.primitive_plane_add(size=300)
    bpy.context.object.data.materials.append(mat((0.02, 0.022, 0.03), 0, 0.25))
    bpy.ops.object.light_add(type="AREA", location=(3, -3, 6))
    key = bpy.context.object
    key.data.energy, key.data.size = 1500, 3
    key.rotation_euler = (math.radians(40), 0, math.radians(45))
    bpy.ops.object.light_add(type="AREA", location=(-4, 2, 3))
    rim = bpy.context.object
    rim.data.energy, rim.data.size, rim.data.color = 600, 2, (0.4, 0.6, 1.0)
    rim.rotation_euler = (math.radians(70), 0, math.radians(-120))
    bpy.ops.object.light_add(type="AREA", location=(0, -2, 8))
    top = bpy.context.object
    top.data.energy, top.data.size = 500, 8
    # big soft panel behind the camera: metals facing the camera reflect it
    bpy.ops.object.light_add(type="AREA", location=(0, -14, 3.5))
    fill = bpy.context.object
    fill.data.energy, fill.data.size = 900, 10
    fill.rotation_euler = (math.radians(90), 0, 0)
    bpy.ops.object.empty_add(location=(0, 0, 1))
    target = bpy.context.object
    bpy.ops.object.camera_add(location=(0, -9, 3.5))
    cam = bpy.context.object
    sc.camera = cam
    cam.data.lens = 35
    c = cam.constraints.new("TRACK_TO")
    c.target, c.track_axis, c.up_axis = target, "TRACK_NEGATIVE_Z", "UP_Y"

    title_m = mat((1, 1, 1), 0, 0.5, emit=2.0)

    def title_size(base, width):  # shrink long titles so they stay in frame
        longest = max(len(l) for l in v["title"].replace("\\n", "\n").split("\n"))
        return min(base, width / max(1, longest))

    kind = v.get("type")

    if kind == "3d_coin":
        bpy.ops.object.empty_add(location=(0, 0, 0.08))
        coin = bpy.context.object
        cm = metal(v.get("metal", "copper"))
        bpy.ops.mesh.primitive_cylinder_add(vertices=128, radius=1.0, depth=0.14)
        body = bpy.context.object
        body.data.materials.append(cm)
        body.parent = coin
        bv = body.modifiers.new("bev", "BEVEL")
        bv.width, bv.segments = 0.02, 3
        bpy.ops.object.shade_smooth()
        for z in (0.07, -0.07):
            bpy.ops.mesh.primitive_torus_add(major_radius=0.93, minor_radius=0.035,
                                             major_segments=128, location=(0, 0, z))
            r = bpy.context.object
            r.data.materials.append(cm)
            r.parent = coin
            bpy.ops.object.shade_smooth()
        front = text(v.get("label", "1¢"), 0.85 if len(v.get("label", "1¢")) <= 3 else 0.45,
                     cm, (0, 0, 0.07), rot=(0, 0, 0), extrude=0.02)
        front.parent = coin
        if v.get("back"):
            back = text(v["back"], 0.3, cm, (0, 0, -0.07), rot=(0, math.pi, 0), extrude=0.02)
            back.parent = coin
        stamp = v.get("stamp", True)
        t_rise = 0.0
        if stamp:
            steel = mat((0.6, 0.62, 0.66), 1.0, 0.35)
            bpy.ops.mesh.primitive_cylinder_add(vertices=96, radius=1.15, depth=3.0, location=(0, 0, 10))
            press = bpy.context.object
            press.data.materials.append(steel)
            pb = press.modifiers.new("bev", "BEVEL")
            pb.width, pb.segments = 0.05, 3
            bpy.ops.object.shade_smooth()
            k(press, "location", 1, 10.0, 2)
            k(press, "location", F(0.16), 6.0, 2)
            k(press, "location", F(0.255), 1.62, 2)
            k(press, "location", F(0.27), 1.58, 2)
            k(press, "location", F(0.30), 1.75, 2)
            k(press, "location", F(0.39), 10.0, 2)
            for i in range(3):
                k(coin, "scale", F(0.26), 1.0, i)
                k(coin, "scale", F(0.27), 0.55 if i == 2 else 1.08, i)
                k(coin, "scale", F(0.31), 1.15 if i == 2 else 1.0, i)
                k(coin, "scale", F(0.34), 1.0, i)
            bpy.ops.object.light_add(type="POINT", location=(0, 0, 0.6))
            fl = bpy.context.object.data
            fl.color = (1, 0.7, 0.3)
            for fr, e in ((0.255, 0), (0.27, 3000), (0.32, 0)):
                fl.energy = e
                fl.keyframe_insert("energy", frame=F(fr))
            t_rise = 0.33
        cross = v.get("cross", False)
        t_end = 0.75 if cross else 0.8
        k(coin, "location", F(t_rise), 0.08, 2)
        k(coin, "location", F(t_rise + 0.14), 2.3, 2)
        k(coin, "rotation_euler", F(t_rise), 0.0, 0)
        k(coin, "rotation_euler", F(t_rise + 0.22), math.radians(450), 0)
        k(coin, "rotation_euler", F(t_rise), 0.0, 2)
        k(coin, "rotation_euler", F(t_end), math.radians(720), 2)
        title_at = 0.62
        if cross:
            xo = text("X", 3.2, mat(COLORS["red"], 0, 0.5, emit=1.6), (0, -0.6, 2.2), extrude=0.08)
            pop(xo, 0.62, 0.68)
            for i in range(3):
                k(coin, "scale", F(0.73), 1.0, i)
                k(coin, "scale", F(0.83), 0.0, i)
                k(xo, "scale", F(0.80), 1.0, i)
                k(xo, "scale", F(0.84), 0.0, i)
            title_at = 0.79
        if v.get("title"):
            ttl = text(v["title"], 0.48, title_m, (0, 0, 2.6 if cross else 4.3))
            pop(ttl, title_at, title_at + 0.09)
        k(cam, "location", 1, (0, -9, 3.5))
        k(cam, "location", F(0.25), (0.8, -5.5, 2.6))
        k(cam, "location", F(0.55), (0, -6.5, 2.6))
        k(cam, "location", N, (0, -8.5, 2.9 if not cross else 2.7))
        k(target, "location", 1, (0, 0, 0.3))
        k(target, "location", F(0.28), (0, 0, 0.6))
        k(target, "location", F(0.5), (0, 0, 2.2))
        k(target, "location", N, (0, 0, 2.5 if cross else 2.9))

    elif kind == "3d_text":
        body = v.get("text", "$1")
        size = min(1.3, 6.2 / max(1, len(body)))
        hero = text(body, size, metal(v.get("metal", "gold")), (0, 0, 9), extrude=0.35)
        hero.data.bevel_depth = 0.03
        hero.data.align_y = "BOTTOM"
        # the built-in font draws "1" as a plain bar that reads like "I"
        if "1" in body and os.path.exists(DIGIT_FONT):
            hero.data.font = bpy.data.fonts.load(DIGIT_FONT)
        k(hero, "location", 1, 9.0, 2)
        k(hero, "location", F(0.18), 0.02, 2)
        k(hero, "location", F(0.22), 0.25, 2)
        k(hero, "location", F(0.26), 0.02, 2)
        k(hero, "rotation_euler", 1, math.radians(90), 0)
        k(hero, "rotation_euler", 1, math.radians(-25), 2)
        k(hero, "rotation_euler", F(0.18), 0.0, 2)
        if v.get("title"):
            ttl = text(v["title"], title_size(0.48, 5.0), title_m, (0, 0, 3.2))
            pop(ttl, 0.4, 0.5)
        k(cam, "location", 1, (-4.0, -6.5, 1.6))
        k(cam, "location", F(0.5), (0, -6.2, 2.2))
        k(cam, "location", N, (2.6, -7.0, 2.8))
        k(target, "location", 1, (0, 0, 0.6))
        k(target, "location", N, (0, 0, 1.8))

    elif kind == "3d_bars":
        items = v.get("items", [])[:5] or [{"label": "?", "value": 1}]
        vmax = max(float(i["value"]) for i in items) or 1.0
        n = len(items)
        gap = 1.5 if n <= 3 else 1.2
        x0 = -gap * (n - 1) / 2
        pre, suf = v.get("prefix", ""), v.get("suffix", "")
        for j, it in enumerate(items):
            x = x0 + j * gap
            h = 0.25 + 3.2 * float(it["value"]) / vmax
            colr = _hex(it.get("color", "gold" if j < n - 1 else "red"))
            bpy.ops.mesh.primitive_cube_add(size=1, location=(x, 0, 0))
            bar = bpy.context.object
            bar.data.materials.append(mat(colr, 0.6, 0.25))
            bm = bar.modifiers.new("bev", "BEVEL")
            bm.width, bm.segments = 0.04, 2
            bar.scale = (gap * 0.62, gap * 0.62, 0.001)
            s0, s1 = 0.12 + 0.1 * j, 0.42 + 0.1 * j
            # grow from the floor: animate z scale and z location together
            k(bar, "scale", F(s0), 0.001, 2)
            k(bar, "scale", F(s1), h, 2)
            k(bar, "location", F(s0), 0.0, 2)
            k(bar, "location", F(s1), h / 2, 2)
            val = it["value"]
            vs = f"{pre}{val:,}{suf}" if isinstance(val, int) else f"{pre}{val}{suf}"
            lab = text(vs, 0.5 if len(vs) <= 5 else 0.36, title_m, (x, -0.2, h + 0.95), extrude=0.03)
            pop(lab, s1 - 0.02, s1 + 0.06)
            name = text(str(it.get("label", "")), 0.32, mat((0.75, 0.77, 0.8), 0, 0.5, emit=0.8),
                        (x, -0.2, h + 0.45), extrude=0.02)
            pop(name, s1 - 0.02, s1 + 0.06)
        if v.get("title"):
            ttl = text(v["title"], title_size(0.55, 7.2), title_m, (0, 0.5, 5.5))
            pop(ttl, 0.05, 0.14)
        k(cam, "location", 1, (-2.2, -8.0, 2.0))
        k(cam, "location", N, (1.8, -8.6, 3.2))
        k(target, "location", 1, (0, 0, 1.9))
        k(target, "location", N, (0, 0, 2.2))
    else:
        raise SystemExit(f"unknown 3D visual type: {kind}")

    # Frame by frame: a single animation render with persistent data left
    # metals black after the first shots (reflections not updated).
    only = os.environ.get("BLENDER_FRAMES")  # e.g. "10,60,120": stills for checks
    frames = [int(x) for x in only.split(",")] if only else range(1, N + 1)
    for f in frames:
        sc.frame_set(min(N, f))
        sc.render.filepath = str(Path(frame_dir) / f"f_{f:04d}.jpg")
        bpy.ops.render.render(write_still=True)


if __name__ == "__main__":
    _build_and_render(sys.argv[1], sys.argv[2])
