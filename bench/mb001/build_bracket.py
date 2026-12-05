"""MB-001 mounting bracket - deterministic build, 1 unit = 1 mm, Z up.

Run: blender -b --factory-startup -P build_bracket.py
Output: bracket-mb001.blend next to this script.

Boolean order matters: the ring is a solid boss until the web is merged, and the
34 mm bore is cut last. Cutting the bore first lets the A-frame fill it and
leaves internal faces that show up as shading artefacts.
"""
import bpy
import bmesh
import math
import os
from mathutils import Vector, Matrix

HERE = os.path.dirname(os.path.abspath(__file__))
OUT_BLEND = os.path.join(HERE, "bracket-mb001.blend")

# ---------------------------------------------------------------- helpers


def reset_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)


def link(ob):
    bpy.context.scene.collection.objects.link(ob)
    return ob


def obj_from_bm(name, bm):
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    me.update()
    return link(bpy.data.objects.new(name, me))


def apply_bool(target, cutter, op="DIFFERENCE"):
    mod = target.modifiers.new("bool_" + cutter.name, "BOOLEAN")
    mod.operation = op
    mod.solver = "EXACT"
    mod.object = cutter
    bpy.context.view_layer.objects.active = target
    bpy.ops.object.modifier_apply(modifier=mod.name)
    bpy.data.objects.remove(cutter, do_unlink=True)


def cyl_z(name, r, z0, z1, x=0.0, y=0.0, seg=64):
    bm = bmesh.new()
    mat = Matrix.Translation((x, y, (z0 + z1) / 2.0))
    bmesh.ops.create_cone(
        bm, cap_ends=True, cap_tris=False, segments=seg,
        radius1=r, radius2=r, depth=(z1 - z0), matrix=mat,
    )
    return obj_from_bm(name, bm)


def cyl_y(name, r, y0, y1, x=0.0, z=0.0, seg=64):
    bm = bmesh.new()
    mat = Matrix.Translation((x, (y0 + y1) / 2.0, z)) @ Matrix.Rotation(math.radians(90), 4, "X")
    bmesh.ops.create_cone(
        bm, cap_ends=True, cap_tris=False, segments=seg,
        radius1=r, radius2=r, depth=(y1 - y0), matrix=mat,
    )
    return obj_from_bm(name, bm)


def rounded_rect(w, d, r, seg=10):
    hw, hd = w / 2.0, d / 2.0
    pts = []
    corners = [
        (hw - r, -hd + r, -90.0, 0.0),
        (hw - r, hd - r, 0.0, 90.0),
        (-hw + r, hd - r, 90.0, 180.0),
        (-hw + r, -hd + r, 180.0, 270.0),
    ]
    for cx, cy, a0, a1 in corners:
        for k in range(seg + 1):
            a = math.radians(a0 + (a1 - a0) * k / seg)
            pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    return pts


def prism(name, pts, a0, a1, plane="Z"):
    bm = bmesh.new()
    if plane == "Z":
        vs = [bm.verts.new((x, y, a0)) for x, y in pts]
    elif plane == "XZ":
        vs = [bm.verts.new((x, a0, z)) for x, z in pts]
    else:
        vs = [bm.verts.new((a0, y, z)) for y, z in pts]
    f = bm.faces.new(vs)
    ret = bmesh.ops.extrude_face_region(bm, geom=[f])
    new_v = [g for g in ret["geom"] if isinstance(g, bmesh.types.BMVert)]
    if plane == "Z":
        vec = (0.0, 0.0, a1 - a0)
    elif plane == "XZ":
        vec = (0.0, a1 - a0, 0.0)
    else:
        vec = (a1 - a0, 0.0, 0.0)
    bmesh.ops.translate(bm, verts=new_v, vec=vec)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    return obj_from_bm(name, bm)


def fillet_polygon(pts, r, seg=6):
    n = len(pts)
    out = []
    for i in range(n):
        A = Vector(pts[(i - 1) % n])
        B = Vector(pts[i])
        C = Vector(pts[(i + 1) % n])
        u = A - B
        v = C - B
        if u.length < 1e-9 or v.length < 1e-9:
            out.append((B.x, B.y))
            continue
        u.normalize()
        v.normalize()
        ang = math.acos(max(-1.0, min(1.0, u.dot(v))))
        if ang < 1e-5 or abs(ang - math.pi) < 1e-5:
            out.append((B.x, B.y))
            continue
        t = min(r / math.tan(ang / 2.0), (A - B).length * 0.46, (C - B).length * 0.46)
        rr = t * math.tan(ang / 2.0)
        p1 = B + u * t
        p2 = B + v * t
        bis = u + v
        if bis.length < 1e-9:
            out.append((B.x, B.y))
            continue
        bis.normalize()
        c = B + bis * (rr / math.sin(ang / 2.0))
        a1 = math.atan2(p1.y - c.y, p1.x - c.x)
        a2 = math.atan2(p2.y - c.y, p2.x - c.x)
        d = (a2 - a1 + math.pi) % (2.0 * math.pi) - math.pi
        for k in range(seg + 1):
            a = a1 + d * k / seg
            out.append((c.x + rr * math.cos(a), c.y + rr * math.sin(a)))
    ded = []
    for p in out:
        if not ded or (Vector(p) - Vector(ded[-1])).length > 1e-7:
            ded.append(p)
    if ded and (Vector(ded[0]) - Vector(ded[-1])).length < 1e-7:
        ded.pop()
    return ded


def cleanup(ob, dist=0.001):
    bm = bmesh.new()
    bm.from_mesh(ob.data)
    bmesh.ops.remove_doubles(bm, verts=list(bm.verts), dist=dist)
    bmesh.ops.recalc_face_normals(bm, faces=list(bm.faces))
    bm.to_mesh(ob.data)
    bm.free()
    ob.data.update()


def mesh_report(tag, ob):
    bm = bmesh.new()
    bm.from_mesh(ob.data)
    nm = sum(1 for e in bm.edges if not e.is_manifold)
    boundary = sum(1 for e in bm.edges if len(e.link_faces) == 1)
    multi = sum(1 for e in bm.edges if len(e.link_faces) > 2)
    print("%s verts=%d faces=%d nonmanifold=%d boundary=%d multi=%d" % (
        tag, len(bm.verts), len(bm.faces), nm, boundary, multi))
    bm.free()


def mat(name, color, metallic, rough):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    bsdf = m.node_tree.nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = (*color, 1.0)
    bsdf.inputs["Metallic"].default_value = metallic
    bsdf.inputs["Roughness"].default_value = rough
    return m

# ---------------------------------------------------------------- geometry


reset_scene()
scene = bpy.context.scene
scene.unit_settings.system = "METRIC"
scene.unit_settings.scale_length = 0.001  # 1 BU = 1 mm

# 1. Base plate 120 x 96 x 12, outside corners R10.
plate = prism("BasePlate", rounded_rect(120, 96, 10, 10), 0.0, 12.0, "Z")

# 2. Raised bosses D20 x 2 around each D12 hole.
hole_xy = [(-48, -36), (48, -36), (48, 36), (-48, 36)]
for i, (hx, hy) in enumerate(hole_xy):
    apply_bool(plate, cyl_z("boss_%d" % i, 10.0, 11.0, 14.0, hx, hy, 64), "UNION")

# 3. Bottom relief pocket 96 x 72, corner R8, 6 deep.
apply_bool(plate, prism("pocket_cut", rounded_rect(96, 72, 8, 10), -1.0, 6.0, "Z"), "DIFFERENCE")

# 4. D12 through holes. The final 0.6 mm edge break chamfers the rims.
for i, (hx, hy) in enumerate(hole_xy):
    apply_bool(plate, cyl_z("hole_%d" % i, 6.0, -2.0, 16.0, hx, hy, 64), "DIFFERENCE")

# 5. Rear plate 70 x 12, Z 12..72. The ring ends 0.5 inside its back face.
rear = prism("RearPlate", [(-35, 36), (35, 36), (35, 48.5), (-35, 48.5)], 10.0, 72.0, "Z")
apply_bool(plate, rear, "UNION")

# 6. A-frame web, 78 wide at the base so it clears the D12 rear bolt holes,
#    16 thick in Y, top merged into the ring wall.
web_pts = [(-39, 10), (39, 10), (26, 44), (14, 58), (-14, 58), (-26, 44)]
apply_bool(plate, prism("Web", web_pts, 32.0, 47.0, "XZ"), "UNION")

# 7. Ring boss: solid OD40 cylinder, centre Z 70, 68 long.
apply_bool(plate, cyl_y("Ring", 20.0, -20.0, 48.0, 0.0, 70.0, 96), "UNION")

# 8. Triangular lightening window with R3 corners, through the web.
win = prism("window_cut", fillet_polygon([(-26, 20), (26, 20), (0, 44)], 3.0, 8), 30.0, 50.0, "XZ")
apply_bool(plate, win, "DIFFERENCE")

# 9. Bore D34 last, so the web cannot intrude into it.
apply_bool(plate, cyl_y("bore_cut", 17.0, -21.0, 49.0, 0.0, 70.0, 96), "DIFFERENCE")

# 10. Clamp slit 4 wide in X, from the ring top past the bore, round bottom.
apply_bool(plate, prism("slit_cut", [(-2, -25), (2, -25), (2, 37), (-2, 37)], 52.0, 95.0, "Z"), "DIFFERENCE")
apply_bool(plate, cyl_y("slit_round", 2.0, -25.0, 37.0, 0.0, 52.0, 32), "DIFFERENCE")

# 11. D16 rear mounting hole below the ring.
apply_bool(plate, cyl_y("rear_hole_cut", 8.0, 34.0, 50.0, 0.0, 45.0, 48), "DIFFERENCE")

cleanup(plate)
mesh_report("MESH_PRE_BEVEL", plate)

# 12. One small edge break everywhere; keep it clamped so it cannot self-intersect.
bev = plate.modifiers.new("edge_break", "BEVEL")
bev.width = 0.6
bev.segments = 2
bev.limit_method = "ANGLE"
bev.angle_limit = math.radians(40)
bev.use_clamp_overlap = True
bpy.context.view_layer.objects.active = plate
try:
    bpy.ops.object.modifier_apply(modifier=bev.name)
    print("EDGE_BREAK applied")
except Exception as exc:
    print("EDGE_BREAK_SKIPPED", exc)
    if bev.name in [m.name for m in plate.modifiers]:
        plate.modifiers.remove(bev)

cleanup(plate)
mesh_report("MESH_FINAL", plate)
plate.name = "MB001_Bracket"
plate.data.name = "MB001_Bracket"

bpy.context.view_layer.objects.active = plate
plate.select_set(True)
try:
    bpy.ops.object.shade_smooth_by_angle(angle=math.radians(30))
except Exception:
    bpy.ops.object.shade_smooth()

plate.data.materials.append(mat("Aluminium", (0.82, 0.82, 0.82), 0.9, 0.35))

# ---------------------------------------------------------------- scene

floor_bm = bmesh.new()
bmesh.ops.create_grid(floor_bm, x_segments=1, y_segments=1, size=300.0)
floor = obj_from_bm("Floor", floor_bm)
floor.location.z = -0.2
floor.data.materials.append(mat("Floor", (0.18, 0.18, 0.18), 0.0, 0.8))

world = bpy.data.worlds.new("World")
world.use_nodes = True
bg = world.node_tree.nodes["Background"]
bg.inputs[0].default_value = (0.05, 0.05, 0.05, 1.0)
bg.inputs[1].default_value = 1.0
scene.world = world


def add_sun(name, energy, angle, rot_deg):
    light = bpy.data.lights.new(name, "SUN")
    light.energy = energy
    light.angle = angle
    ob = link(bpy.data.objects.new(name, light))
    ob.rotation_euler = tuple(math.radians(a) for a in rot_deg)
    return ob


add_sun("KeySun", 3.0, 0.20, (50.0, 0.0, 35.0))
add_sun("FillSun", 1.0, 0.30, (60.0, 0.0, -140.0))

cam_data = bpy.data.cameras.new("Camera")
cam_data.lens = 50.0
cam_data.sensor_width = 36.0
cam = link(bpy.data.objects.new("Camera", cam_data))
cam.location = (150.0, -165.0, 115.0)
target = Vector((0.0, 0.0, 40.0))
cam.rotation_euler = (target - cam.location).to_track_quat("-Z", "Y").to_euler()
scene.camera = cam

scene.render.engine = "CYCLES"
scene.cycles.samples = 64
scene.cycles.use_adaptive_sampling = False
scene.cycles.use_denoising = True
scene.cycles.denoiser = "OPENIMAGEDENOISE"
scene.cycles.seed = 0
scene.render.resolution_x = 1280
scene.render.resolution_y = 960
scene.render.resolution_percentage = 100
scene.render.film_transparent = False
scene.render.image_settings.file_format = "PNG"
scene.render.image_settings.color_mode = "RGB"
scene.view_settings.view_transform = "AgX"
scene.view_settings.look = "None"
scene.view_settings.exposure = 0.0

print("BUILD_OK dims=%s zmin=%.2f zmax=%.2f" % (
    tuple(round(v, 2) for v in plate.dimensions),
    min((plate.matrix_world @ Vector(c)).z for c in plate.bound_box),
    max((plate.matrix_world @ Vector(c)).z for c in plate.bound_box),
))

bpy.ops.wm.save_as_mainfile(filepath=OUT_BLEND)
print("SAVED", OUT_BLEND)
