# MB-001 render bench v5 — launch geometry is a real lever, and four dead ends worth measuring

Blender 5.3.0 · 1280×960 · AgX · AMD RX 590 GME (gfx803) through ZLUDA v5 ·
reference is the 256 spp CPU + OIDN render (`sweep/truth256.png`).

v4 changed **arithmetic** (fast math). v5 changes **nothing but launch geometry**:
which block size each kernel is declared with. No instruction in the kernel is
different, so the output is bit-identical by construction — and it was checked
anyway. Every gain below is scheduling, and cannot be bought by trading quality.

## 1. How block size is decided, measured

`ccl_gpu_kernel(threads, max_regs)` expands to
`__launch_bounds__(threads, GPU_KERNEL_MIN_BLOCKS(threads, max_regs))`
(`kernel/device/cuda/config.h`). NVRTC emits no `.maxntid`, so this macro is the
only thing that carries the block size into the PTX. Blender then launches each
kernel at exactly the `maxntid` it reads back from `cuOccupancyMaxPotentialBlockSize`.

COMGR's register allocation responds to `maxntid` in **steps, not continuously**
(`cuFuncGetAttribute` on four separately built modules):

| maxntid | NUM_REGS | LOCAL_SIZE |
|---|---|---|
| 384 | 128 | 23,824 B |
| 512 | 128 | 23,824 B |
| 576 / 640 / 704 / 768 | 84 | 23,904 B |
| 1024 | 64 | 23,984 B |

`LOCAL_SIZE` barely moves across a 2× register range, which is the first hint
that it is not spill volume (see §4).

And the CUDA and HIP paths disagree in Blender's own source
(`kernel/device/gpu/block_sizes.h`) — HIP uses **1024** for the active-index,
prefix-sum and sorted-index kernels; the CUDA path uses **512**. ZLUDA presents
as CUDA, so this build was running the smaller number:

```c
#ifdef __HIP__
#  define GPU_PARALLEL_ACTIVE_INDEX_DEFAULT_BLOCK_SIZE 1024
#else
#  define GPU_PARALLEL_ACTIVE_INDEX_DEFAULT_BLOCK_SIZE 512
#endif
```

## 2. What the wider blocks bought

All paired, interleaved inside one process, `use_denoising=false` so the GPU
trace is essentially the whole measurement. Kernel swapped between renders;
direction is counted per pair.

| change | pairs | delta |
|---|---|---|
| `intersect_closest` / `intersect_shadow` 512 → 1024 | 4/4 | **−1.0%** |
| parallel primitives (active-index, prefix-sum, sorted-index) 512 → 1024 | 3/3 | **−0.6%** |
| `shade_shadow` 512 → 1024 | 3/3 | **−0.4%** |
| `init_from_camera` 512 → 1024 | 3/3 | **−0.7%** |
| the `v6` stack vs the v4 `blk512` base | 5/5 | **≈−0.9%** |

The four changes overlap on the same critical path, so they do not add: the
`v6` stack measures −0.5% / −0.6% / −1.6% on the three interference-free pairs
(median ≈ −0.6%, mean −0.9%). `v7` is `v6` plus the separately measured
`init_from_camera` change; that combined stack was not itself run as one pair,
so it is not quoted as a single number.

The parallel-primitive result has a mechanical explanation, not a vibe.
`gpu_parallel_active_index_array_impl` ends with **one global
`atomic_fetch_and_add_uint32` per block, all against the same counter**
(`kernel/device/gpu/parallel_active_index.h:131`). At 512 threads a 1,228,800-pixel
tile is 2,400 blocks per pass; at 1024 it is 1,200. Halving the block count halves
the serialisation on a single cache line, and these passes run once per sample.

`shade_surface` is the exception that proves the rule: it refuses wider blocks.
Its complete measured curve at 8 spp:

| threads/block | regs | waves/CU | vs 512 |
|---|---|---|---|
| 256 | 128 | 8, as 2 blocks | +9% |
| 384 | 128 | 6 | +5% |
| **512** | **128** | **8, one block** | **best** |
| 576–768 | 84 | 12 | +5.5% |
| 1024 | 64 | 16 | +8% |

Shade wants registers and ILP, not occupancy. Occupancy is a red herring for the
vertex-shading kernel and a real lever for every traversal/compaction kernel.

## 3. The ladder on the v5 base

One variant per fresh Blender process, 3 renders of each variant, 5 timed reps
per render after a warm-up. The table reports the **minimum over all 15
timings** and the median of the three scored renders. `vs parity` is against the
64 spp `parity` row, which reproduces the v3 baseline settings exactly and is
the anchor for the whole table.

| preset | spp | denoise | time | vs parity | PSNR vs truth | SSIM | px > 5/255 |
|---|---|---|---|---|---|---|---|
| `s2_AN` | 2 | FAST/FAST + RGB/ALB/NRM | 0.868 s | 11.0× | 45.11 dB | 0.99541 | 0.822% |
| `rgb_fast` | 8 | FAST/FAST + **RGB only** | 1.157 s | 8.3× | 49.72 dB | 0.99681 | 0.294% |
| `base` | 8 | FAST/FAST + RGB/ALB/NRM | 1.229 s | 7.8× | **50.12 dB** | 0.99711 | 0.289% |
| `dq_bal` | 8 | FAST/**BALANCED** | 1.490 s | 6.4× | 50.43 dB | 0.99754 | 0.258% |
| `s12_AN_bal` | 12 | FAST/BALANCED | 1.798 s | 5.3× | 51.16 dB | 0.99775 | 0.197% |
| `s16_AN` | 16 | FAST/FAST | 1.845 s | 5.2× | 52.03 dB | 0.99784 | 0.157% |
| `s16_AN_bal` | 16 | FAST/BALANCED | 2.095 s | 4.6× | 52.34 dB | 0.99804 | 0.142% |
| `s32_AN` | 32 | FAST/FAST | 3.077 s | 3.1× | 53.29 dB | 0.99811 | 0.101% |
| `s32_AN_bal` | 32 | FAST/BALANCED | 3.316 s | 2.9× | 53.85 dB | 0.99834 | 0.080% |
| `s48_AN_bal` † | 48 | FAST/BALANCED | 4.726 s | 2.0× | 54.23 dB | 0.99844 | 0.062% |
| `s32_AN_acc` | 32 | **ACCURATE/HIGH** | 6.717 s | 1.4× | 55.17 dB | 0.99875 | 0.054% |
| `s64_AN_acc` | 64 | ACCURATE/HIGH | 9.447 s | 1.01× | 55.98 dB | 0.99892 | 0.031% |
| `parity` | 64 | ACCURATE/HIGH, 12 bounces | 9.553 s | 1.00× | **56.31 dB** | 0.99893 | 0.031% |

† One of the three `s48` renders collapsed to 40.69 dB (spread 13.5 dB) — the
known OIDN wedge, not a render difference. The median is shown; this rung is
not recommended for delivery.

Read the table as a trade, not a ranking:

- **8 spp stays the best value point.** 16 spp costs +50% for +1.90 dB — a much
  better exchange rate than `dq_bal` (+0.30 dB for +21%) or `rgb_fast`
  (−0.40 dB for −6%). Buy samples before denoiser quality.
- **BALANCED only starts to pay at 32 spp**: +0.31 dB at 8, +0.31 at 16,
  **+0.56 at 32** for +8% time. Below 32 the sample axis dominates.
- **ACCURATE/HIGH is the top-end tool**: +1.32 dB over 32/BALANCED for 2.0×.
  At 64 spp it is 0.81 dB above 32/ACC for 2.4× — diminishing, but still the
  best per-second option above 50 dB.
- **`rgb_fast` is a real frontier point, not a bug**: 6% faster than `base` for
  0.40 dB. Use it when the last 0.4 dB does not matter; otherwise albedo+normal
  is the better 6%.

Two cross-checks anchor the table:

**Identical pixels.** The launch-geometry change cannot alter arithmetic, and it
didn't: `base` still scores exactly **50.1240 dB**, the same value measured for
`blk512` before this round.

**Absolute times are lower than v4's, and that is not the kernel.** This run's
`parity` is 9.553 s at 56.31 dB against v4's 11.592 s at the same 56.31 dB — the
identical settings, 18% apart. The 8 spp `base` row moved by the same 18%
(1.229 vs 1.458 s). A machine-state difference scaled both rows equally; the
paired v7-vs-blk512 measurement is only −0.5% to −1.6%. Do not read the 1.21×
parity improvement as a kernel gain.

### The bounce optimum moves with sample count

The same 12-bounce setting that costs **−2.09 dB at 8 spp** is worth **+0.33 dB
at 64 spp** (`parity` 56.31 vs `s64_AN_acc` 55.98, +1.1% time). At low spp the
extra path length adds more variance than the bias it removes; by 64 spp the
variance has averaged away and the missing indirect light is the residual error.
4 bounces is correct for the 8 spp delivery preset; the 64 spp reference row
needs the full 12.

## 4. Four dead ends, with the mechanism rather than the outcome

### Adaptive sampling cannot fire at 8 spp

Timing it looks merely disappointing; reading the metric explains why. From
`kernel/film/adaptive_sampling.h` the convergence test is a **per-check delta**,
not an absolute noise level:

```c
const float error = error_difference / (0.0001f + error_normalize);
const bool did_converge = (error < threshold);
```

where `error_difference` is `|I_mean − I_previous_check| · exposure / sample`.
At 8 spp that quantity is far above the maximum settable threshold (1.0) for
every pixel in the frame. Measured: thresholds 0.05, 0.10, 0.20, 0.50 and 0.90
produce **byte-identical images** to the non-adaptive base (50.1240 dB each,
5/5), while costing +1% to +8% for the estimation passes. Not one pixel ever
culled. Adaptive sampling is a ~100+ spp feature; at 8 spp it is pure overhead.

### More bounces is not more accuracy at low spp

Bounces ≥3 had measured as free, so piling on more looked harmless:

| bounces | time | PSNR vs truth |
|---|---|---|
| 4 (base) | 1.199 s | 50.124 dB |
| 6 | ~+2% | 50.188 dB |
| 8 | ~+2% | 50.188 dB |
| 12 | +33% | **48.037 dB** |

12 bounces is **2.09 dB worse** than 4, because the extra path length adds far
more variance than it removes bias at 8 samples per pixel, and OIDN then has a
noisier image to work with. (It reverses by 64 spp — see §3.) 6 bounces buys
+0.064 dB for ~+2%, which is a worse
exchange rate than simply spending those milliseconds on another sample
(≈+0.26 dB/spp in this range). 4 bounces stays the delivered setting.

### The 23.8 kB `shade_surface` private frame is reserved, not touched

`shade_surface` reports `LOCAL_SIZE_BYTES = 23,824` at every register budget from
64 to 128, which looked like a spill catastrophe. It is not:

- the PTX contains **no `.local` declaration** — only `cvta.to.local` with
  `st.local`/`ld.local` at offsets 0…40;
- the local region carries `.pragma "used_bytes_mask 3855"`, i.e. bytes 0–3 and
  8–11 only;
- `init_from_camera`, which does the same byval-struct dance once per camera ray,
  reports **80 B**;
- and doubling `init_from_camera` occupancy to hide that latency gained ≤0.7%.

A 23.8 kB per-thread frame that is almost entirely untouched costs nothing.
This closes the question opened in v4.

### `--extra-device-vectorization` is inert

`fm_vec.fix.ptx` and `fm_blk512.fix.ptx` are **byte-identical** (SHA256 prefix
`1A4CF5B451048062`). Zero render cost, zero effect.

Also re-confirmed and still rejected: runtime `use_light_tree=False` is 4% faster
and **−0.79 dB** (49.335 vs 50.124) — the light tree earns its 4%.

## 5. Caveats

- Ambient load moves absolute times by several percent. Only paired,
  same-session numbers are compared, and the reported figure is the **minimum**
  over all timed reps, which is the statistic that survives interference.
- OIDN occasionally darkens a contiguous wedge on an otherwise identical render.
  It happened once in this round (`i3`, 50.0469 vs 50.1240) and is why every rung
  near the frontier is rendered 3× and scored by median.
- Cross-session drift is ±6%. Nothing here is compared across sessions.

## 6. Reproduce

```powershell
# masked, fast-math, geometry-tuned kernel
powershell -File sweep\build_lean.ps1 -Tag fm_v7 -Mask 3221225472 -Define __KERNEL_LEAN__ `
  -BlockThreads 512 -IsectThreads 1024 -ShadowShadeThreads 1024 -ParThreads 1024 -InitThreads 1024
python sweep\cu_probe.py $repo\out\fm_v7.fix.ptx kernel_gpu_integrator_shade_surface,kernel_gpu_integrator_init_from_camera
powershell -File sweep\setup_slots.ps1 -Slots "v7=$repo\out\fm_v7.fix.ptx" -Then v7

# paired A/B, then the ladder
powershell -File sweep\ab_kernels.ps1 -Sequence "blk512:a1,v7:a2,blk512:a3,v7:a4" -Variant nodn
powershell -File sweep\run_batch.ps1 -Variants "s2_AN,base,dq_bal,s12_AN_bal,s16_AN,parity" -Repeat 3 -Prefix v5
python sweep\ladder.py v5
```
