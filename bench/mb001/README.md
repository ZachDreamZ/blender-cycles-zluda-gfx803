# MB-001 bracket — the Cycles quality ladder

A real scene, not a verification grid: one machined aluminium bracket, studio
lights, 1280×960, AgX. It answers the question the synthetic scenes cannot —
**how much of a 64 spp render can you remove before the image changes?**

Everything here is measured on the RX 590 GME (gfx803) through ZLUDA, Blender
5.3.0, same geometry, camera and lights for every row. The reference is a
**256 spp CPU + OIDN** render (`truth256.png`, 82.9 s), so a cheap denoiser
cannot flatter itself against another denoised image.

![Quality ladder](evidence.png)

## Result

One preset per Blender process, 96×72 warm-up excluded, min of 7 reps
(baseline and ACCURATE rows: 3).

| preset | spp | denoise | time | speedup | PSNR vs truth | SSIM | px > 5/255 |
|---|---|---|---|---|---|---|---|
| `baseline` | 64 | ACCURATE/HIGH + RGB/ALB/NRM | 11.532 s | 1.00× | 56.31 dB | 0.99893 | 0.031% |
| `high` | 32 | ACCURATE/HIGH + RGB/ALB/NRM | 7.811 s | 1.48× | 55.17 dB | 0.99875 | 0.054% |
| `high16` | 16 | ACCURATE/HIGH + RGB/ALB/NRM | 6.059 s | 1.90× | 53.94 dB | 0.99852 | 0.094% |
| `quality32` | 32 | FAST/FAST + RGB | 4.197 s | 2.75× | 53.19 dB | 0.99801 | 0.108% |
| `quality` | 16 | FAST/FAST + RGB/ALB/NRM | 2.559 s | 4.51× | 52.03 dB | 0.99784 | 0.157% |
| `fast` | 8 | FAST/FAST + RGB/ALB/NRM | 1.852 s | 6.23× | 50.12 dB | 0.99711 | 0.289% |
| `delivery` | 2 | FAST/FAST + RGB | 1.070 s | 10.78× | 45.16 dB | 0.99438 | 1.080% |

All rows keep **4 diffuse bounces**, with one exception: the 64 spp `baseline`
row uses the 12-bounce preset in `render_v3.py`. At 16 spp the two settings
agree within 0.06 dB; at 64 spp the 12-bounce row is **+0.33 dB** (measured in
`reports/bench_v5.md`). The CPU baseline at the same 64 spp
settings is 24.73 s, so the *patch itself* is worth 2.1× at equal settings;
the table above is preset-vs-preset on the same GPU. Run-to-run spread on the
7–12 s rows is about ±0.3 s (a fresh-process `render_fast.py high` measured
8.09 s at the same 55.17 dB).

## The bounce trap (the reason the first bench was wrong)

The first fast preset cut `diffuse_bounces` from 4 to 2 and reported 41.4 dB.
That looked like sample noise. It was not. A 2-bounce render has a hard
ceiling of **42.4 dB** against the 256 spp truth — 64 spp with 2 bounces
scores 42.41 dB, barely above the 2 spp version. The missing indirect light is
a fixed bias and no amount of sampling recovers it.

Restoring 4 diffuse bounces costs nothing (1.07 s either way) and lifts the
2 spp preset from 41.42 to **45.16 dB**. `max_bounces=4` with
`diffuse_bounces=4` is then identical to the 12-bounce default within 0.06 dB
at 16 spp — glossy and transmission bounces are never taken in this scene.

## Reading the ladder

- **8 spp is visually indistinguishable from the baseline.** The 1:1 crops in
  the sheet match, and a 3× nearest-neighbour check on the three worst-error
  regions (`zoom.png`) found peak errors of 19–30/255 on individual pixels in
  soft shadow gradients — no smeared edge, no lost bevel. Only the 2 spp row
  is visibly softer.
- **10× and exact parity do not coexist here.** 10.8× costs 11.2 dB and moves
  1.08% of pixels by more than 5/255. The fastest rung that survives 3×
  inspection is 6.2×.
- **The denoiser is half the budget at the high end.** The 11.53 s baseline is
  7.4 s of path tracing plus 4.1 s of OIDN. `ACCURATE/HIGH` is worth +2.4 dB
  at 8 spp but turns a 1.85 s render into a 5.47 s one. `denoising_use_gpu`
  does not help: OIDN fails with `operation not supported` under ZLUDA.
- **Adaptive sampling did nothing.** Thresholds 0.001–0.5 at max 64/128/256
  all produced bit-identical output at the full sample count; Cycles never
  early-terminated on this scene.
- **Reference caveat.** `truth256.png` uses the same `ACCURATE/HIGH` denoiser
  as the baseline, so 56.31 dB includes denoiser agreement; `FAST` candidates
  are penalised partly for using a different denoiser. The crops and the
  outlier share are the settings-independent check.

## Later reports

Two further rounds are in `reports/`:

- **`reports/bench_v4.md`** — arithmetic. A self-built NVRTC fast-math kernel,
  a scene-feature mask, and the ZLUDA failure mode that silently drops a module
  it cannot parse.
- **`reports/bench_v5.md`** — launch geometry. Block-size changes worth 0.5–1.6%
  at bit-identical pixels, the full `shade_surface` occupancy curve, adaptive
  sampling closed as inert at 8 spp, and the bounce optimum reversing between
  8 and 64 spp.

Nothing in either round changes the quality table above: the 8 spp `fast` row
is still **50.12 dB**, reproduced at **1.229 s** on this machine in the v5 run.

## Reproduce

```powershell
# scene (deterministic build, 1 unit = 1 mm)
blender -b --factory-startup -P build_bracket.py

# one preset per process; warm-up excluded
blender -b bracket-mb001.blend -P render_v3.py -- baseline out\baseline.png
blender -b bracket-mb001.blend -P render_v3.py -- fast     out\fast.png

# score every render against the 256 spp truth
python metrics.py out metrics.json truth256.png
```

`render_fast.py` carries the `delivery` / `fast` / `quality` / `high` presets
for production use. The 96×72 warm-up excludes ZLUDA's kernel JIT from the
steady-state number; cold first frames are 1.6–1.7 s.

## Files

| file | what |
|---|---|
| `SPEC.md` | the CAD sheet transcribed: dimensions, tolerance, fillets, material |
| `build_bracket.py` | deterministic scene build (geometry, lights, camera) |
| `render_v3.py` | the presets used for the table |
| `render_fast.py` | production `delivery` / `fast` / `quality` / `high` presets |
| `metrics.py` | PSNR, SSIM, MAE, outlier-pixel share vs a reference |
| `truth256.png` | 256 spp CPU + OIDN reference, 82.9 s |
| `evidence.png` | 1:1 crops, scores and times for every rung |
| `zoom.png` | 3× crops of the worst-error regions at 8 spp |
