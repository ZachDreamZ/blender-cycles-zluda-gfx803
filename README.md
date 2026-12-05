# Cycles path tracing on an AMD RX 590 (gfx803) through ZLUDA

> **Just want it working?** [Download `Setup-Cycles-GPU.exe`](https://github.com/ZachDreamZ/blender-cycles-zluda-gfx803/releases/latest), double-click,
> render. It finds Blender 5.3, installs four files, and hash-checks each one. Copy-by-hand
> instructions, a drop-in zip, uninstall and troubleshooting are in
> **[docs/INSTALL.md](docs/INSTALL.md)**.

Blender 5.3 ships Cycles kernels for CUDA (SASS cubins), HIP (gfx1010+) and oneAPI. A Polaris card
such as the **RX 590 is gfx803**, which none of those cover. ZLUDA can translate CUDA to HIP on
gfx803, but it only accepts **PTX**, and Blender ships **SASS**.

This repo closes that gap: it builds the Cycles CUDA kernel from **Blender's own shipped sources,
unmodified**, with NVRTC for `compute_86`, rewrites the instructions ZLUDA's gfx803 backend cannot
handle, and installs the result into Blender's kernel slot. What comes out is real Cycles path
tracing on the GPU:

```
Added device "AMD Radeon RX590 GME [ZLUDA]" with id "CUDA_AMD Radeon RX590 GME [ZLUDA]_0000:01:00".
Path tracing on: AMD Radeon RX590 GME [ZLUDA] (CUDA)
```

![GPU vs CPU reference across six test scenes](docs/images/verification.png)

Every test scene matches the CPU at an energy ratio of **1.0000** (21 scenes, every one 1.0000 to
four decimals). Wall-clock speedup is **1.1–3.7×** depending on how CPU-bound the scene is, and the
GPU uses **15–32× fewer CPU-seconds** per frame, which is what matters when several renders run at
once.

### A real scene, and what "faster" costs

The synthetic grid proves correctness; **MB-001** proves it on a machined bracket at 1280×960 with
studio lights. At identical 64 spp settings the GPU takes **11.53 s** against **24.73 s** on the CPU.
The same GPU frame with full-bounce presets takes **1.85 s** at 50.1 dB against a 256 spp CPU
reference (6.2×, visually identical at 1:1), **7.81 s** at 55.2 dB (1.5×, 1.1 dB short of the
11.5 s baseline), or **1.07 s** at 45.2 dB (10.8×). The interesting part is where the quality goes:
cutting `diffuse_bounces` to 2 caps the image at 42.4 dB no matter how many samples you render. The
ladder, the trap and the reproduce commands are in **[bench/mb001](bench/mb001/README.md)**.

## Status

| | |
|---|---|
| Blender | 5.3.0, Windows 10 x64 |
| GPU | AMD Radeon RX 590 GME, Polaris 30, **gfx803**, 4 GB |
| Driver | 31.0.21925.1001 (AMD Adrenalin, HIP 5.7 runtime) |
| ZLUDA | 3.9.6, `rocm5` variant |
| Blender sources touched | **none** — the kernel is compiled from the shipped tree as-is |
| Verified | 21 scenes, GPU vs CPU, same seed and sample count: all 1.0000 |

Both engines on the same card: EEVEE runs on Vulkan, Cycles runs through ZLUDA.

![EEVEE on Vulkan, Cycles on GPU, Cycles on CPU](docs/images/eevee-vulkan.png)

## Install

Windows 10/11 x64, **Blender 5.3.x**, an AMD **gfx803** card (RX 470 / 480 / 570 / 580 / 590,
RX 550 / 560, R9 Fury / Nano), with the AMD Adrenalin driver already installed.

**Option A — one click.** Download **`Setup-Cycles-GPU.exe`** from
[Releases](https://github.com/ZachDreamZ/blender-cycles-zluda-gfx803/releases/latest) and run it.
It locates Blender 5.3, prints exactly what it will change, installs, and verifies every file
against a SHA-256 compiled into the exe. Other switches: `--check`, `--uninstall`,
`--blender <dir>`, `--no-guard`.

**Option B — copy four files.** Download **`ZLUDA-Cycles-5.3-manual.zip`** and copy:

| from the zip (or your driver) | to |
|---|---|
| `nvcuda.dll` | `<Blender>\nvcuda.dll` |
| `kernel_sm_86.cubin.zst` | `<Blender>\5.3\scripts\addons_core\cycles\lib\` |
| `gpu_guard.py` | `<Blender>\5.3\scripts\startup\` |
| `C:\Windows\System32\amd_comgr.dll` | `<Blender>\amd_comgr_2.dll` |

Full walkthrough, what each file does, uninstall and troubleshooting:
**[docs/INSTALL.md](docs/INSTALL.md)**.

The first Cycles render waits 2–3 minutes while ZLUDA JIT-compiles the kernel for your card; it is
cached per kernel hash afterwards. The startup guard is optional — delete `gpu_guard.py` if you
would rather pick the device yourself.

![One-click install, measured on a stock Blender 5.3 tree](docs/images/installer.png)

That sheet is the published exe run against a hand-restored stock tree, not a mock-up: `--check`
says exit 1 before, install exits 0, Cycles renders on the GPU, EEVEE still renders on Vulkan, and
`--uninstall` returns the exact stock kernel hash.

## What had to be solved

1. **Driver-version gate.** Blender 5.3 requires `CUDA driver version 580+`; ZLUDA reports 12040.
   One immediate in `nvcuda.dll` is patched to report 13000 (`scripts/patch_nvcuda.py`).
2. **No PTX in the shipped kernel.** `kernel_sm_86.cubin.zst` is a SASS cubin. ZLUDA cannot read it,
   so `cuModuleLoadData` succeeds (it parses lazily) while all 78 `cuModuleGetFunction` calls return
   500. The kernel is rebuilt from Blender's own `cycles/source` tree instead.
3. **`suld` / `sust` are rejected on gfx803.** Surface ops used for the render buffer fail to
   assemble. They are rewritten out of the PTX; `tex.*` is kept and verified correct (texture
   sampling works).
4. **`copysign.f32` breaks the whole module.** Not just wrong results: ZLUDA fails to resolve *any*
   symbol in a module containing it. The rewrite has to be exact — see the trap below.

### The trap that cost the most time

PTX is `copysign.f32 d, sign_source, magnitude` — the **reverse** of CUDA C's
`copysignf(magnitude, sign_source)`, and the reverse of every intuition you bring to it. A rewrite
with the operands swapped computes `a + |a|`: negative inputs collapse to 0, positive ones double.

The symptom was subtle: **smooth-shaded normals collapsed to (0,0,±1)**. Only
`packed_normal::decode()` calls `copysign`; flat shading goes through `triangle_normal()` and was
perfect. Every smooth sphere rendered as if all its normals faced the camera.

![Before and after the copysign fix](docs/images/copysign-fix.png)

It was found with a **seconds-fast oracle** rather than five-minute Blender rebuilds: NVRTC compiles
a tiny `.cu`, ctypes drives the ZLUDA driver API directly, and the result is diffed against a Python
reference. `tools/gputest.py` is that oracle, generalised.

| build | cases | wrong | worst error |
|---|---|---|---|
| `copysign.f32` left intact | 136 | module will not load (500) | — |
| and/or rewrite | 136 | 132 | 0.985 |
| **abs/neg/setp/selp, sign source first** | **136** | **0** | **0.000000** |

## Build it yourself

Prerequisites: Blender 5.3 installed, ZLUDA 3.9.6 (`rocm5`) unpacked next to `blender.exe` together
with `amd_comgr_2.dll`, and the CUDA NVRTC 12.x redistributable.

```powershell
# one-time: point the scripts at your install (or pass -BlenderDir)
$env:BLENDER_DIR = "C:\Program Files\Blender Foundation\Blender 5.3"
$env:NVRTC_DIR   = "C:\path\to\nvidia\cuda_nvrtc\bin"

# 1. patch the driver-version gate in your copy of nvcuda.dll (backup kept as .orig)
python scripts\patch_nvcuda.py "$env:BLENDER_DIR\nvcuda.dll"

# 2. materialise the kernel source tree from your Blender install
python scripts\prepare_tree.py

# 3. build and install (≈90 s compile; first JIT after this is ≈150–175 s, then cached)
powershell -File scripts\build_kernel.ps1
```

Verify that the GPU is really rendering — do **not** trust `scene.cycles.device == 'GPU'`, it is a
request, not a fact:

```powershell
blender -b --factory-startup some.blend --debug-cycles --python tools\verify_gpu.py -- 64
```

`tools/verify_gpu.py` renders once and prints `RENDER_WALL`, `RENDER_CPU` and `RATIO`. On the GPU the
process is blocked on the device, so the ratio is ~0.8–1.0; a CPU render sits at 6–9. It exits 2 when
the render was CPU-bound, so it can be used as a check.

A `.blend` saved with `device='CPU'` still renders on CUDA, because the optional companion guard is
an install-level startup script.

## Repo layout

```
scripts/         build pipeline: prepare_tree -> build_kernel -> fix_copysign -> strip_surface -> install
installer/       Setup-Cycles-GPU.exe source, its build script, the startup guard, the manual zip files
shim/            NVRTC pre-include shims (NVRTC ships no <stdint.h>)
tools/           the driver-level oracle (gputest.py), a verification render, image comparison
bench/mb001/     the bracket scene, its five presets, the 256 spp reference and the quality ladder
docs/INSTALL.md  one-click install, manual copy, uninstall, troubleshooting
docs/EVIDENCE.md full measured evidence: verification matrix, isolation experiments, negative results
docs/images/     the labelled comparison sheets used in this README
third_party/     upstream ZLUDA licence texts, for the DLL redistributed in releases
```

## A false lead worth recording

The first build had every light scene dimmer than the CPU, with rectangular area lights at 0.78×
and disk lights exact. That pointed at Blender's spherical-rectangle area sampler, so I replaced it
with uniform-area sampling and an exact solid-angle pdf. The numbers went to 1.0000, so it looked
like a real fix.

It was not. The original sampler calls `copysignf` — the function whose rewrite was broken at the
time. With the operand order corrected, the **original** Blender code scores 1.0000 as well, and my
replacement turned out to be the source of a 0.04 % deficit that had survived every other bisect
(scattering volume + area light + at least one bounce). Removing the patch removed the residual.

The lesson is cheap to state and expensive to learn: when a primitive looks broken, check the
transformations you applied to it before you rewrite the library.

## Where the real fixes belong

This is a workaround at the PTX level. The durable fixes are upstream:

- **ZLUDA**: translate `copysign.f32` for gfx803 instead of failing the module, and handle
  `suld`/`sust`. Both are ordinary instructions; the gfx803 backend is the only one affected.
- **Blender/Cycles**: `packed_normal` is the sole consumer of `copysign`; a ternary or branchless
  equivalent would cost nothing and would make the kernel portable to more backends.

## License

The scripts, installer and tools are GPL-2.0-or-later. The release assets are the only binaries
published here:

- **`nvcuda.dll`** — ZLUDA 3.9.6 `rocm5` (Apache-2.0 OR MIT), with two bytes patched to report
  CUDA 13.0. Upstream licence texts are in `third_party/zluda/`; the patch is described in
  `installer/manual/nvcuda-PATCHED.txt` and reproducible with `patch_nvcuda.ps1`.
- **`kernel_sm_86.cubin.zst`** — the Cycles kernel compiled from Blender's own Cycles sources,
  GPL-2.0-or-later. Its complete corresponding source is the Cycles tree shipped inside your own
  Blender install plus this repo's rewrite scripts and the exact NVRTC command line — see
  `NOTICE.md`.
- **`amd_comgr_2.dll`** is never redistributed. Both install paths copy it from the AMD driver
  already on the machine.

See `NOTICE.md`.
