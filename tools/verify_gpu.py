"""Render the current scene on whatever device Cycles actually picks, and prove which one it was.

`scene.cycles.device == 'GPU'` is a request, not a fact: if the kernel fails to load, Cycles falls
back to the CPU and the property still says GPU. This script measures instead - it renders once and
compares CPU time against wall time.

    blender -b --factory-startup --debug-cycles scene.blend --python verify_gpu.py -- [spp] [out.png]

GPU:  RENDER_CPU / RENDER_WALL is roughly 0.8-1.0 (the driver thread blocks on the GPU).
CPU:  RENDER_CPU / RENDER_WALL is 6-9 (all cores busy).

Exit code 0 when the render looks GPU-accelerated, 2 when it looks CPU-bound.

With `--debug-cycles` Blender also prints the authoritative line:

    Path tracing on: AMD Radeon RX590 GME [ZLUDA] (CUDA)
"""

import os
import sys
import time

import bpy

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
spp = int(argv[0]) if len(argv) > 0 else 32
out = argv[1] if len(argv) > 1 else os.path.join(
    os.environ.get("TEMP", "/tmp"), "cycles_verify_gpu.png")

scene = bpy.context.scene
if scene.render.engine != "CYCLES":
    scene.render.engine = "CYCLES"

if scene.camera is None:
    bpy.ops.mesh.primitive_uv_sphere_add(radius=1.0, location=(0, 0, 1))
    bpy.ops.object.shade_smooth()
    bpy.ops.object.camera_add(location=(0, -5, 1.5), rotation=(1.35, 0, 0))
    scene.camera = bpy.context.object

scene.cycles.samples = spp
scene.cycles.use_denoising = False
if scene.render.resolution_x > 480:
    scene.render.resolution_percentage = max(10, int(480 * 100 / scene.render.resolution_x))

prefs = bpy.context.preferences.addons["cycles"].preferences
print("COMPUTE_DEVICE_TYPE", getattr(prefs, "compute_device_type", "<unset>"))
for d in prefs.devices:
    print("DEVICE", d.type, "use=%-5s" % d.use, d.name)

scene.render.filepath = out
t0 = time.perf_counter()
t_cpu0 = time.process_time()
bpy.ops.render.render(write_still=True)
wall = time.perf_counter() - t0
cpu = time.process_time() - t_cpu0

ratio = cpu / wall if wall > 0 else 0.0
print("RENDER_WALL %.2f RENDER_CPU %.2f RATIO %.2f" % (wall, cpu, ratio))
print("OUT", out)

if ratio > 2.0:
    print("VERDICT CPU-BOUND - the kernel did not load; check --debug-cycles for the reason")
    sys.exit(2)

print("VERDICT GPU - CPU time is blocked on the device")
