# ZLUDA × Cycles on the RX 590 (gfx803) — evidence

Everything below was executed on this machine. Numbers are measured, not estimated.

Last updated: 2026-12-04.

## Status

| Path | State |
|---|---|
| EEVEE / Workbench on Vulkan | works; GPU `3D` engine at 102 % peak; forced on every launch by `5.3/scripts/startup/gpu_guard.py` |
| **Cycles path tracing on the GPU** | **works** — `Path tracing on: AMD Radeon RX590 GME [ZLUDA] (CUDA)`, 21 test scenes at energy ratio 1.0000 vs the CPU |
| Blender sources modified | **none** — the kernel is compiled from the shipped `cycles/source` tree as-is |

Plain `blender.exe` needs no wrapper: `nvcuda.dll` (ZLUDA) and `amd_comgr_2.dll` sit next to
`blender.exe`, so the ZLUDA CUDA implementation is loaded by name resolution.

Representative result (480×360, 256 spp, same seed):

| scene | GPU wall | CPU wall | speedup | GPU CPU-s | CPU CPU-s | CPU-s ratio | energy |
|---|---|---|---|---|---|---|---|
| tex | 2.99 s | 11.14 s | 3.7× | 2.72 | 58.98 | 21.7× | 1.0000 |
| bsdf_glossy | 4.01 s | 9.23 s | 2.3× | 2.33 | 74.31 | 31.9× | 1.0000 |
| shape_rect | 3.28 s | 8.02 s | 2.4× | 2.56 | 60.86 | 23.8× | 1.0000 |
| hard_clean | 3.50 s | 7.13 s | 2.0× | 3.31 | 56.91 | 17.2× | 1.0000 |
| torture | 4.65 s | 15.97 s | 3.4× | 4.70 | 130.42 | 27.7× | 1.0000 |
| torture_vol | 27.15 s | 60.58 s | 2.2× | 24.36 | 475.88 | 19.5× | 1.0000 |

## The chain

1. **Version gate.** Blender 5.3 rejects the CUDA device with `CUDA driver version 580 or above is
   required`; ZLUDA reports `DRIVER_VERSION = 12040`. Patched `nvcuda.dll` file offset `0xB82`
   (`c7 01 08 2f 00 00` → `c7 01 c8 32 00 00`) so `cuDriverGetVersion` returns 13000. Verified via
   ctypes: `rc=0 version=13000`.
2. **Kernel format.** Blender 5.3 ships `kernel_sm_86.cubin.zst`, a SASS cubin with no PTX, which
   ZLUDA cannot translate. The kernel is instead built from Blender's own shipped Cycles sources
   with NVRTC 12.9 (`--gpu-architecture=compute_86`), then zstd-compressed into the same slot.
   ZLUDA JITs that PTX for gfx803 through comgr.
3. **Unsupported ops.** ZLUDA's gfx803 path rejects `sust.*` (7 sites) and `suld.*` (1); `tex.*`
   works. `strip_surface.py` replaces `suld` with zeros and drops `sust`; texture sampling is kept
   and verified correct.
4. **`copysign.f32`.** Any module containing it fails to resolve at all
   (`cuModuleGetFunction` → 500 "named symbol not found"), not merely miscomputes. Every occurrence
   must be rewritten in the PTX before installation.

## The `copysign` trap

PTX `copysign.f32 d, a, b` takes the **sign from `a`** and the **magnitude from `b`** — the reverse
of CUDA C's `copysignf(magnitude, sign_source)`. NVRTC emits `copysign.f32 d, (-nx), t` for
`copysignf(t, -nx)`.

The first rewrite used `and`/`or` on the sign bit; ZLUDA mistranslated it, so `copysign` degenerated
to `a + |a|` (negative → 0, positive → doubled). Symptom: **smooth-shaded normals collapsing to
(0,0,±1)**, because `util/types_normal.h::packed_normal::decode()` is the only consumer and flat
shading goes through `triangle_normal()`.

Verified with a driver-level oracle (`gputest.py`: NVRTC + the ZLUDA driver API through ctypes, run
on the RX 590, compared against a double-precision Python reference):

| build | cases | mismatched | worst error |
|---|---|---|---|
| no rewrite (`copysign.f32` intact) | 136 | module fails to load (500) | — |
| and/or rewrite | 136 | 132 | 0.985 |
| **abs/neg/setp/selp, sign source first** | **136** | **0** | **0.000000** |

Effect on renders (GPU vs CPU energy):

| scene | broken rewrite | corrected |
|---|---|---|
| smooth sphere, uniform white world | 0.9146 | **1.0000** |
| normal-as-emission probe (max abs error) | 0.749 | **0.000** |
| glass sphere + checkerboard | 0.9731 | **1.0000** |
| smooth sphere + area light | 0.634 | **1.0000** |

## False lead: the area-light patch

Before the operand order was understood, rectangular area lights rendered at ~0.78× and disk lights
were exact. That pointed at `rectangle_light_sample()` in `kernel/light/area.h`, so it was replaced
with uniform-area sampling plus an exact solid-angle pdf, and `area_light_eval_from_intersection`
was changed to evaluate at the hit point.

That patch produced 1.0000 on the light scenes, so it was kept. It was wrong twice over:

- The original sampler calls `copysignf`. With the operand order corrected, **unpatched Blender
  sources** also measure 1.0000.
- The patch itself introduced a 0.04 % deficit in scenes with a scattering volume + area light +
  at least one bounce (0.9996), which survived every bisect (spp, seed, bounce count, light tree,
  anisotropy, absorption).

Measured after removing the patch, on the same .blend files, same seed, 256 spp:

| scene | patched area.h | unpatched (final) |
|---|---|---|
| shape_rect | 1.0000 | 1.0000 |
| size_10p0 | 1.0000 | 1.0000 |
| ab_area5 | 1.0000 | 1.0000 |
| dim_area5 | 1.0000 | 1.0000 |
| shape_disk | 1.0000 | 1.0000 |
| torture_vol | 0.9996 | **1.0000** |

The old kernel is kept for comparison as `out/cycles_kernel.area-patch.ptx`
(SHA256 prefix `DE6DD8043BD436A5`). No part of that patch survives in the final build.

## Verification matrix (final kernel)

CPU and GPU rendered from the same .blend, same seed, 256 spp. `ratio` is linear-light energy
GPU/CPU; `corr` is per-pixel correlation.

| scene | ratio | corr |
|---|---|---|
| tex | 1.0000 | 1.00000 |
| emit | 1.0000 | 1.00000 |
| bsdf_diffuse | 1.0000 | 1.00000 |
| bsdf_glossy | 1.0000 | 1.00000 |
| light_point | 1.0000 | 1.00000 |
| light_small | 1.0000 | 1.00000 |
| size_1p0 | 1.0000 | 1.00000 |
| size_2p5 | 1.0000 | 1.00000 |
| size_10p0 | 1.0000 | 1.00000 |
| shape_disk | 1.0000 | 1.00000 |
| shape_rect | 1.0000 | 1.00000 |
| ab_area5 | 1.0000 | 1.00000 |
| ab_area10d8 | 1.0000 | 1.00000 |
| ab_mesh5 | 1.0000 | 1.00000 |
| dim_area5 | 1.0000 | 1.00000 |
| hard_clean (glass + checker) | 1.0000 | 1.00000 |
| sph_smooth_area | 1.0000 | 1.00000 |
| torture (glass, rough metal, mix closure, checker, emission mesh, point + area + sun, gradient world) | 1.0000 | 1.00000 |
| torture_vol (+ homogeneous scattering volume) | 1.0000 | 0.99996 |
| probe_sph_smooth_world (lossless energy probe) | 1.0000 | 1.00000 |
| normal_nsmooth (normal → emission) | 1.0000 | 1.00000 |

Volume isolation variants, all 1.0000: pure absorption, isotropic scattering, Henyey-Greenstein
(anisotropy 0.6), world-lit multi-scatter (`volume_bounces = 6`), direct only (`max_bounces = 0`),
area light removed, volume removed, `volume_bounces` 1 / 3.

## Numeric oracle

`gputest.py` also verifies the individual maths functions on gfx803 against a double-precision
reference: `atan2f` ≤ 3.6e-7, `tanf` 3e-6 relative, `expf` ≤ 4.8e-7, `sqrtf`, and the packed-normal
encode/decode round trip (136/136 exact).

## Build and install

```
powershell -File scripts\build_kernel.ps1
```

Does: NVRTC compile (~90 s, ~11.6 MB PTX) → `fix_copysign.py` → `strip_surface.py` →
`install_ptx.py` (zstd → `5.3/scripts/addons_core/cycles/lib/kernel_sm_86.cubin.zst`).
The shipped cubin is backed up once as `.orig`.

Installed kernel (2026-12-04):

| | |
|---|---|
| PTX | 12,124,618 B |
| compressed | 1,502,850 B |
| `copysign.f32` remaining | 0 |
| `suld` / `sust` remaining | 0 / 0 |
| SHA256 | `8B25B75FBA6980A1…` |

Byte-identical check: decompressing the installed `.zst` reproduces the built PTX exactly
(`MATCH True`).

First ZLUDA JIT after a kernel change takes ~150–175 s and is cached per kernel hash afterwards.

## Negative result: Blender's own PTX kernel

Blender 5.3 also ships `kernel_compute_75.ptx.zst` — PTX, not SASS. If that could be installed
directly, the NVRTC build would disappear from this pipeline. It cannot, and the failure is worth
recording precisely.

Measured on that file:

| property | value |
|---|---|
| decompressed | 13,085,789 B |
| `.version` / `.target` | 8.8 / sm_75 |
| `.entry` count | 78 |
| `copysign.f32` sites | 617 |
| `suld` / `sust` | 1 / 7 |

The same two rewrites used for the working kernel (`fix_copysign.py`, `strip_surface.py`) apply
cleanly: 13,166,085 B out, 617 `copysign` sites rewritten, `suld` zeroed, 7 `sust` dropped, 30
`tex.` kept, compressed to 1,263,727 B into the kernel slot.

It does not render. `cuModuleLoadData` still reports success, then **all 78** `cuModuleGetFunction`
lookups return 500 — every entry, including `kernel_gpu_integrator_reset` — and the render aborts:

```
ERROR Not found in cuModuleGetFunction(&kernel.function, cuModule, function_name.c_str())
ERROR Unable to load kernel kernel_gpu_integrator_reset
```

Three things this rules out:

- **Not a name mismatch.** The PTX declares exactly the 78 `.entry` names Blender looks up, at the
  same `.version 8.8` and `address_size 64` as the working module.
- **Not a comgr or HIP rejection.** Those happen during JIT; this failure lands 1.75 s into the
  process, against the 150–175 s a real kernel change costs, so the module never reaches HIP.
- **Not fixable by the existing rewrites.** They were applied and changed nothing about the outcome.

The rejection is inside ZLUDA's PTX front end. This ZLUDA build exposes no debug log for that
stage (`ZLUDA_COMGR_LOG_LEVEL` only covers the later comgr step), so the root cause is **not
established**. The one clean difference from the working kernel is provenance: this module comes
from CUDA 12.9 / NVVM targeting `sm_75`, while the working one is NVRTC 12.x output for `sm_86`. A
parser limitation tied to that older compiler's output is the obvious hypothesis, and it is
unverified.

Practical consequence for users: none — both install paths ship the working kernel. For the
pipeline it means `build_kernel.py` cannot be replaced by a text rewrite of Blender's shipped PTX.

## EEVEE on the same card

`eevee_torture_hi.png`: 2560×1920, 512 samples, `BLENDER_EEVEE`, backend `VULKAN`.

| measurement | value |
|---|---|
| wall | 60.56 s |
| process CPU time | 2.00 s |
| GPU engine `3D` utilisation | max 102 %, mean 53 % over 87 one-second samples |

The CPU is idle while the GPU renders, which is the signature of a real GPU frame.

## Verifying that the GPU is actually used

Never trust `scene.cycles.device == 'GPU'`; it is a request, not a fact. Use `--debug-cycles`:

```
blender -b --factory-startup some.blend --debug-cycles --python tools/verify_gpu.py -- 64
```

Expected lines:

```
Added device "AMD Radeon RX590 GME [ZLUDA]" with id "CUDA_AMD Radeon RX590 GME [ZLUDA]_0000:01:00".
Path tracing on: AMD Radeon RX590 GME [ZLUDA] (CUDA)
```

A .blend deliberately saved with `device='CPU'` renders as `Path tracing on: ... (CUDA)` because
`gpu_guard.py` runs as an install-level startup script, including under `--factory-startup`.

Second check: CPU-time accounting. GPU renders show `RENDER_CPU / RENDER_WALL ≈ 0.8–1.0`; CPU
renders show 6–9.

## Hardware

- GPU: AMD Radeon RX 590 GME, Polaris 30, **gfx803**, 4 GB. Driver 31.0.21925.1001.
- CPU: Ryzen 5 5600G, 15.8 GB RAM. Windows 10.

## Files

- `C:\Users\Vendex\tools\zluda\` — ZLUDA 3.9.6 (rocm5), `amd_comgr_2.dll`, patched `nvcuda.dll`.
- `C:\Users\Vendex\tools\zluda-cycles\` — build pipeline, `out\cycles_kernel.final.ptx`,
  `out\cycles_kernel.area-patch.ptx` (discarded variant), this file.
- `...\5.3\scripts\startup\gpu_guard.py` — always-on enforcement, log at
  `%USERPROFILE%\.cache\blender-gpu-guard.log`.
- Test harness: `%TEMP%\opencode\zluda\gputest.py` (driver-level oracle), `cmp_two.py`,
  `verify_table.py`.
