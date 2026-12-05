"""Final v3 presets: full-bounce quality lock plus the delivery preset.

Usage:
  blender -b bracket-mb001.blend -P sweep/render_v3.py -- <preset> <out.png>
"""
import bpy
import json
import os
import statistics
import sys
import time

argv = sys.argv[sys.argv.index("--") + 1:]
preset, out_png = argv[0], os.path.abspath(argv[1])

scene = bpy.context.scene
cy = scene.cycles
prefs = bpy.context.preferences.addons["cycles"].preferences
prefs.compute_device_type = "CUDA"
prefs.get_devices()
for d in prefs.devices:
    d.use = d.type == "CUDA"

scene.render.engine = "CYCLES"
cy.device = "GPU"
scene.render.resolution_x = 1280
scene.render.resolution_y = 960
scene.render.resolution_percentage = 100
scene.render.image_settings.file_format = "PNG"
scene.render.image_settings.color_mode = "RGB"
scene.render.use_file_extension = False

FULL = dict(max_bounces=4, diffuse_bounces=4, glossy_bounces=4,
            transmission_bounces=0, transparent_max_bounces=4)
PRESETS = {
    "baseline": dict(samples=64, max_bounces=12, diffuse_bounces=4, glossy_bounces=4,
                     transmission_bounces=12, transparent_max_bounces=8,
                     denoising_prefilter="ACCURATE", denoising_quality="HIGH",
                     denoising_input_passes="RGB_ALBEDO_NORMAL"),
    "delivery": dict(FULL, samples=2, denoising_prefilter="FAST",
                     denoising_quality="FAST", denoising_input_passes="RGB"),
    "fast": dict(FULL, samples=8, denoising_prefilter="FAST",
                 denoising_quality="FAST", denoising_input_passes="RGB_ALBEDO_NORMAL"),
    "quality": dict(FULL, samples=16, denoising_prefilter="FAST",
                    denoising_quality="FAST", denoising_input_passes="RGB_ALBEDO_NORMAL"),
    "quality32": dict(FULL, samples=32, denoising_prefilter="FAST",
                      denoising_quality="FAST", denoising_input_passes="RGB"),
    "high": dict(FULL, samples=32, denoising_prefilter="ACCURATE",
                 denoising_quality="HIGH", denoising_input_passes="RGB_ALBEDO_NORMAL"),
    "high16": dict(FULL, samples=16, denoising_prefilter="ACCURATE",
                   denoising_quality="HIGH", denoising_input_passes="RGB_ALBEDO_NORMAL"),
}
if preset not in PRESETS:
    raise SystemExit("unknown preset " + preset)
c = PRESETS[preset]

cy.use_adaptive_sampling = False
cy.use_denoising = True
cy.denoiser = "OPENIMAGEDENOISE"
cy.denoising_use_gpu = False
cy.use_light_tree = True
cy.use_fast_gi = False
cy.use_auto_tile = True
cy.tile_size = 2048
cy.seed = 0
for k, v in c.items():
    setattr(cy, k, v)
samples = cy.samples

scene.render.resolution_x = 96
scene.render.resolution_y = 72
cy.samples = 1
scene.render.filepath = out_png + ".warm"
t0 = time.perf_counter()
bpy.ops.render.render(write_still=True)
warm = time.perf_counter() - t0

scene.render.resolution_x = 1280
scene.render.resolution_y = 960
cy.samples = samples

reps = 3 if preset == "baseline" else 7
times = []
for _ in range(reps):
    scene.render.filepath = out_png
    t0 = time.perf_counter()
    bpy.ops.render.render(write_still=True)
    times.append(round(time.perf_counter() - t0, 3))

result = {
    "preset": preset,
    "samples": samples,
    "bounces": [cy.max_bounces, cy.diffuse_bounces, cy.glossy_bounces,
                cy.transmission_bounces, cy.transparent_max_bounces],
    "denoise": [cy.denoising_prefilter, cy.denoising_quality, cy.denoising_input_passes],
    "warmup_s": round(warm, 3),
    "times": times,
    "min_s": min(times),
    "median_s": round(statistics.median(times), 3),
    "out": out_png,
}
with open(out_png + ".json", "w", encoding="utf-8") as fh:
    json.dump(result, fh, indent=1)
print("V3_JSON " + json.dumps(result))
