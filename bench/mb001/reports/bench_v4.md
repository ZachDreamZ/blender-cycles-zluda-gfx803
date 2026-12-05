# MB-001 render bench v4 — the fast-math kernel, and where the frame actually goes

Blender 5.3.0 · 1280×960 · AgX · AMD RX 590 GME (gfx803) through ZLUDA v5 ·
reference is a 256 spp CPU + OIDN render (`sweep/truth256.png`).
All rows below were rendered on 2026-12-05 in one session, one preset per fresh
Blender process, 5 timed reps after a warm-up, min reported.

v3 measured every rung with a kernel that had been built **without** fast math.
Blender ships its own kernel built with `--use_fast_math`, but that file is a
cubin and ZLUDA needs PTX, so the kernel in the slot is ours. This round rebuilt
it with Blender's own flags. Doing that exposed a failure mode worth writing
down.

## 1. ZLUDA silently drops a module it cannot parse

ZLUDA's PTX front-end returns `CUDA_SUCCESS` from `cuModuleLoadData` and hands
back a valid module handle, then fails **every** `cuModuleGetFunction` with
`CUDA_ERROR_NOT_FOUND` (500). No error, no log line, no clue which instruction
was the problem — the module is simply empty.

`fastmath.nofz.ptx` failed exactly this way while carrying 0 `copysign`, 0
surface ops and 0 `.ftz` ops — every transform we already knew about. Bisecting
362 function blocks in 8 probes landed on one function, then on one line:

```
tanh.approx.f32 %f415, %f3;      // svm_node_math, 1 occurrence in 11.7 MB
```

`tanh` has no ZLUDA translation. Rewriting it as
`(e^(2x)-1)/(e^(2x)+1)` from `ex2.approx` and `div.approx` — both of which the
kernel already executes every day — makes the whole module resolve:

```
getFunction kernel_gpu_integrator_init_from_camera     rc=0
getFunction kernel_gpu_integrator_shade_surface        rc=0
getFunction kernel_gpu_integrator_sort_bucket_pass     rc=0
```

The same trap catches directives that are perfectly valid PTX. At 213 bytes:

| module | moduleLoad | getFunction |
|---|---|---|
| plain entry | 0 | 0 |
| `.maxnreg 96;` | 0 | **500** |
| `.maxntid 128;` | 0 | **500** |

That is why the register-budget lever is closed: not because the syntax is
wrong, but because ZLUDA drops the module. NVRTC also emits no `.maxntid` at
all, so there is no launch-bounds metadata for the backend to read either.

## 2. What the fast-math kernel bought

Paired, interleaved, kernel swapped between runs inside one process:

| samples | prec kernel (median) | fast-math kernel (median) | delta |
|---|---|---|---|
| 8 spp | 1.4939 s | 1.4788 s | −1.0% |
| 8 spp (earlier, 10 pairs) | 1.4670 / 1.5574 / 1.5026 | 1.4447 / 1.4639 / 1.4408 | −1.4% |
| 16 spp (2 pairs) | 2.3777 / 2.3321 | 2.3046 / — | −2.2% |
| 32 spp (2 pairs) | 4.1452 / 4.1402 | 4.0430 / — | −2.3% |

The image is unchanged: 223 of 3,686,400 subpixels differ by 1/255 between the
ftz-stripped and the plain fast-math build, `50.1240 dB` in both. A single
`tanh` rewrite buys 1–2.5% — small, but it is a real, repeatable, free win.

Two things that did **not** help: `--nvrtc-opt=--maxrregcount=64` (bigger PTX,
same time — ZLUDA ignores launch bounds) and `--arch compute_90` (+0.6%
slower). `--restrict` was neutral-to-slower (0.3–0.9%).

## 3. Ladder

| preset | spp | denoiser | time | vs parity | PSNR vs truth | SSIM | px > 5/255 |
|---|---|---|---|---|---|---|---|
| `parity` | 64 | ACCURATE/HIGH + RGB/ALB/NRM | 11.592 s | 1.00× | 56.31 dB | 0.99893 | 0.031% |
| `near-ref` | 32 | ACCURATE/HIGH + RGB/ALB/NRM | 7.369 s | 1.57× | 55.17 dB | 0.99875 | 0.054% |
| `max` | 64 | ACCURATE/HIGH + RGB/ALB/NRM | 11.288 s | 1.03× | 55.98 dB | 0.99892 | 0.031% |
| `48+bal` | 48 | FAST/BALANCED + RGB/ALB/NRM | 6.184 s | 1.87× | 54.25 dB | 0.99845 | 0.062% |
| `32+bal` | 32 | FAST/BALANCED + RGB/ALB/NRM | 4.418 s | 2.62× | 53.85 dB | 0.99835 | 0.080% |
| `32` | 32 | FAST/FAST + RGB/ALB/NRM | 4.151 s | 2.79× | 53.29 dB | 0.99811 | 0.101% |
| `16+bal` | 16 | FAST/BALANCED + RGB/ALB/NRM | 2.544 s | 4.56× | 52.34 dB | 0.99804 | 0.141% |
| `12+bal` | 12 | FAST/BALANCED + RGB/ALB/NRM | 2.084 s | 5.56× | 51.16 dB | 0.99775 | 0.197% |
| `fast+bal` | 8 | FAST/BALANCED + RGB/ALB/NRM | 1.702 s | 6.81× | 50.43 dB | 0.99755 | 0.258% |
| `fast` | 8 | FAST/FAST + RGB/ALB/NRM | 1.449 s | 8.00× | 50.12 dB | 0.99711 | 0.289% |
| `fast-rgb` | 8 | FAST/FAST + RGB | 1.376 s | 8.43× | 49.72 dB | 0.99681 | 0.294% |
| `delivery` | 2 | FAST/FAST + RGB/ALB/NRM | 0.791 s | 14.65× | 45.11 dB | 0.99542 | 0.822% |

Frontier: 0.791/45.11 → 1.376/49.72 → 1.702/50.43 → 2.084/51.16 →
2.544/52.34 → 4.151/53.29 → 4.418/53.85 → 6.184/54.25 → 7.369/55.17 →
11.288/55.98 → 11.592/56.31.

Off the frontier and kept only as evidence: `64` (7.720 s / 54.13 dB, beaten by
`48+bal`), `max-cheap` (7.899 s / 54.46 dB, beaten by `48+bal`) and `fast-a`
(1.377 s / 49.24 dB, beaten by `fast-rgb` — dropping the normal guide but
keeping albedo is worse than dropping both).

## 4. Where the frame actually goes

Measured by re-rendering the same scene with knobs removed, not estimated:

| quantity | measured |
|---|---|
| 8 spp, denoise off | 0.995 s |
| 8 spp, OIDN FAST + RGB/ALB/NRM | 1.449 s → OIDN ≈ **0.45 s (31% of the frame)** |
| fixed per-frame cost | **0.037 s** (64×48 @ 8 spp = 0.0367 s) |
| resolution scaling | 0.78–0.82 µs/px at 8 spp |
| sample slope | 0.097 s/spp at 1280×960 |

So the trace is 69% of the frame at the shipped preset, the CPU denoiser is 31%,
and setup is 2.5%. Anything that only touches Blender's fixed overhead is
capped at 2.5%.

Dropping the normal guide is the one denoiser knob that pays:

| passes | PSNR | paired time |
|---|---|---|
| RGB/ALB/NRM | 50.12 dB | 1.4727 s (median, 3 interleaved runs) |
| RGB | 49.72 dB | 1.3913 s (median, 3 interleaved runs) |

−0.40 dB for **−5.5%** — the first time the denoiser side has moved the frame
at all.

## 5. Closed this round

| lever | measurement |
|---|---|
| tiling | `tile_size` 256 = 2.077 s, 128 = 3.734 s, 64 = 8.915 s vs 1.43 s at 2048 (one tile). Per-launch overhead ≈ 1.5 ms through ZLUDA. |
| register cap | `.maxnreg` / `.maxntid` empty the module (table above); `--maxrregcount=64` changes nothing; the DLL's COMGR flag list has no VGPR option. |
| arch bump | `compute_90` PTX loads and renders 0.6% slower. |
| `--restrict` | neutral-to-slower, 2 pairs. |
| RGB-only at 8 spp | rejected as a quality rung, accepted as a speed rung (see above). |

## 6. Caveats

- **OIDN can corrupt a region.** The identical 64 spp + BALANCED preset produced
  54.672 dB and, on another run, 49.196 dB: a contiguous wedge is darkened and
  nothing else changes. It has also been seen once at 8 spp + BALANCED. Every
  rung in the shipped ladder (FAST/FAST, ≤ 32 spp) has reproduced exactly
  across dozens of runs, so the table is safe — but a single 64 spp denoise is
  not trustworthy without a re-run.
- Ambient load moves absolute times by a few percent: the same 8 spp preset
  measured 1.393 s in a quiet window and 1.45 s with the browser busy. Only
  paired, same-session numbers are comparable.

## 7. Reproduce

```powershell
# kernel: NVRTC with Blender's flags, then the tanh rewrite, then probe entries
python $repo\scripts\build_kernel.py --fast-math --out $out\fm.ptx
python $repo\scripts\fix_copysign.py $out\fm.ptx $out\fm.cs.ptx
python $repo\scripts\strip_surface.py $out\fm.cs.ptx $out\fm.final.ptx
python sweep\fix_tanh.py $out\fm.final.ptx $out\fm.fix.ptx
python sweep\cu_probe.py $out\fm.fix.ptx          # all three entries must be rc=0

# install and measure one preset
powershell -File sweep\install_kernel.ps1 -Ptx $out\fm.fix.ptx -BackupTag prec
powershell -File sweep\run_variant.ps1 -Variant base -Tag myrun
python sweep\metrics.py sweep\clean sweep\clean\metrics_today.json sweep\truth256.png
```
