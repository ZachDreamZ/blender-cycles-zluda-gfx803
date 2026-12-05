# MB-001 MOUNTING BRACKET — build spec

Source: the supplied CAD sheet "MOUNTING BRACKET / MB-001", difficulty HARD, all dimensions mm,
tolerance ±0.1 unless noted, edge fillets R3 minimum, hole chamfer 0.5 x 45°, material aluminium.
This file resolves the values the sheet leaves implicit so all three build agents produce the same part.

Work in millimetres: 1 Blender unit = 1 mm. Z up. Base bottom sits at Z = 0, part centred on X = 0, Y = 0.

## 1. Base plate
- 120 (X) x 96 (Y) x 12 (Z), top face at Z = 12.
- Outside vertical corners R10. Top and bottom perimeter edges R3.
- 4 through holes Ø12, centres at X = ±48, Y = ±36 (96 x 72 pattern), 0.5 x 45 chamfer both ends.
- Raised bosses Ø20 x 2 tall around each hole on the top face (local height 14, matching the 14 dim).
- Bottom relief pocket 96 x 72, corner R8, depth 6 (Z = 0 to 6), centred.

## 2. Upright and ring
- Ring (horizontal boss) axis along Y, centre at Z = 70, X = 0.
  - OD Ø40, bore Ø34 through.
  - Exposed length 50 in front of the upright; overall 68 from the back face of the upright.
- Clamp slit: 4 wide in X, cut from the top of the ring down past the bore, bottom R3.
- Upright web under the ring: A-frame in front view, 90 wide at the base, tapering into the ring,
  thickness 16 in Y, with a triangular lightening window (R3 corners) through it.
- Rear plate: 70 wide (X), 12 thick (Y), from Z = 12 to Z = 72, at the back of the part,
  with a Ø16 through hole (axis Y) at Z = 60 on the centreline.
- Gusset: 30° triangular web from the rear plate to the underside of the ring, R3 fillets.
- All external edges R3 unless the drawing shows a sharper edge.

## 3. Scene contract (identical for all three agents)
- Camera: location (150, -165, 115), aimed at (0, 0, 40), lens 50 mm, sensor 36 mm.
- Resolution 1280 x 960, 100 %, PNG, film transparent OFF.
- World: flat grey, colour (0.05, 0.05, 0.05), strength 1.0.
- Key sun: strength 3.0, angle 0.20 rad, rotation (50°, 0°, 35°).
- Fill sun: strength 1.0, angle 0.30 rad, rotation (60°, 0°, -140°).
- Floor plane 600 x 600 at Z = 0 (part sits on it), matte dark grey (0.18), roughness 0.8.
- Material: aluminium, Principled BSDF, base colour (0.82, 0.82, 0.82), metallic 0.9, roughness 0.35.
- Colour management: AgX, look None, exposure 0.
- Samples: 64 for all three engines (Cycles samples / EEVEE TAA render samples), denoise ON for Cycles.

## 4. Deliverables per agent
- `builds/build_<agent>.py` — the bpy build script (reproducible from an empty scene).
- `builds/bracket_<agent>.blend` — saved scene.
- `renders/<agent>.png` — the render.
- `renders/<agent>.log` — Blender stdout with the engine/device evidence.
- `reports/<agent>.md` — command, engine, device/backend proof line, RENDER_WALL, RENDER_CPU,
  samples, resolution, and 3 lines on the geometry actually built.

Agents: `cycles-zluda` (Cycles GPU via ZLUDA), `eevee-vulkan` (EEVEE on Vulkan), `cycles-cpu` (Cycles CPU).
