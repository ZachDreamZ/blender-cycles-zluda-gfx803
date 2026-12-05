"""Production render presets for the MB-001 scene.

Usage:
  blender -b bracket-mb001.blend -P render_fast.py -- <out.png> [delivery|fast|quality|high] [--reps N] [--no-warm]

delivery   2 spp, OIDN FAST on RGB       1.07 s   45.2 dB vs 256 spp truth
fast       8 spp, OIDN FAST on RGB+AN    1.85 s   50.1 dB, visually identical at 1:1
quality   16 spp, OIDN FAST on RGB+AN    2.56 s   52.0 dB
high      32 spp, OIDN ACCURATE/HIGH     7.81 s   55.2 dB (1.1 dB below the 11.5 s baseline)

All presets keep 4 diffuse bounces. Cutting to 2 bounces caps quality at
42.4 dB no matter how many samples are rendered, so it is not offered.
"""
import bpy
import json
import os
import sys
import time

argv = sys.argv[sys.argv.index("--") + 1:]
out_png = os.path.abspath(argv[0])
preset = argv[1] if len(argv) > 1 and not argv[1].startswith("--") else "fast"
do_warm = "--no-warm" not in argv
reps = 1
if "--reps" in argv:
    reps = max(1, int(argv[argv.index("--reps") + 1]))

PRESETS = {
    "delivery": {"samples": 2, "prefilter": "FAST", "quality": "FAST", "passes": "RGB"},
    "fast": {"samples": 8, "prefilter": "FAST", "quality": "FAST", "passes": "RGB_ALBEDO_NORMAL"},
    "quality": {"samples": 16, "prefilter": "FAST", "quality": "FAST", "passes": "RGB_ALBEDO_NORMAL"},
    "high": {"samples": 32, "prefilter": "ACCURATE", "quality": "HIGH", "passes": "RGB_ALBEDO_NORMAL"},
}
if preset not in PRESETS:
    raise SystemExit("preset must be delivery, fast, quality or high")
cfg = PRESETS[preset]

scene = bpy.context.scene
cy = scene.cycles
prefs = bpy.context.preferences.addons["cycles"].preferences

# GPU when the ZLUDA CUDA device is present, CPU otherwise.
gpu = False
try:
    prefs.compute_device_type = "CUDA"
    prefs.get_devices()
    for d in prefs.devices:
        d.use = d.type == "CUDA"
        gpu = gpu or d.type == "CUDA"
except Exception:
    gpu = False

scene.render.engine = "CYCLES"
cy.device = "GPU" if gpu else "CPU"
cy.samples = cfg["samples"]
cy.use_adaptive_sampling = False
cy.use_denoising = True
cy.denoiser = "OPENIMAGEDENOISE"
cy.denoising_input_passes = cfg["passes"]
cy.denoising_prefilter = cfg["prefilter"]
cy.denoising_quality = cfg["quality"]
cy.max_bounces = 4
cy.diffuse_bounces = 4
cy.glossy_bounces = 4
cy.transmission_bounces = 0
cy.transparent_max_bounces = 4
cy.use_light_tree = True
cy.use_fast_gi = False
cy.use_auto_tile = True
cy.tile_size = 2048
cy.seed = 0

scene.render.image_settings.file_format = "PNG"
scene.render.image_settings.color_mode = "RGB"
scene.render.resolution_percentage = 100
scene.render.use_file_extension = False

warm_s = None
if do_warm:
    rx, ry = scene.render.resolution_x, scene.render.resolution_y
    scene.render.resolution_x, scene.render.resolution_y = 96, 72
    cy.samples = 1
    scene.render.filepath = out_png + ".warm"
    t0 = time.perf_counter()
    bpy.ops.render.render(write_still=True)
    warm_s = round(time.perf_counter() - t0, 3)
    scene.render.resolution_x, scene.render.resolution_y = rx, ry
    cy.samples = cfg["samples"]

scene.render.filepath = out_png
times = []
for _ in range(reps):
    t0 = time.perf_counter()
    bpy.ops.render.render(write_still=True)
    times.append(round(time.perf_counter() - t0, 3))
wall = min(times)

result = {
    "preset": preset,
    "device": "GPU (ZLUDA CUDA)" if gpu else "CPU",
    "samples": cy.samples,
    "resolution": [scene.render.resolution_x, scene.render.resolution_y],
    "warmup_s": warm_s,
    "times_s": times,
    "wall_s": wall,
    "denoise": "OIDN " + cfg["prefilter"] + " prefilter / " + cfg["quality"] + " quality / " + cfg["passes"],
    "bounces": {"max": 4, "diffuse": 4, "glossy": 4, "transmission": 0},
    "out": out_png,
}
with open(out_png + ".json", "w", encoding="utf-8") as fh:
    json.dump(result, fh, indent=1)
print("FAST_JSON " + json.dumps(result))
