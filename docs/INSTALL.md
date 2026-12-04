# Install

Two ways to do this. Both end in the same four files, and both are undone by the same uninstall.

Supported: **Blender 5.3.x, 64-bit, Windows 10/11** on an **AMD gfx803** card (Polaris: RX 470 /
480 / 570 / 580 / 590, RX 550 / 560; or Fiji: R9 Fury / Nano). The Cycles kernel ABI is tied to the
Blender minor version, so a 5.3 kernel will not load in 5.4 — the installer refuses rather than
half-installing.

**You need the AMD Adrenalin driver installed first.** It provides `amd_comgr.dll`, Vulkan and the
HIP runtime; nothing here can substitute for it.

---

## Option A — one click

1. Download **`Setup-Cycles-GPU.exe`** from the [Releases page](../../releases).
2. Double-click it. Windows asks for administrator rights — it installs into `Program Files`.
   (The exe is not code-signed, so SmartScreen may say "Windows protected your PC":
   **More info → Run anyway**.)
3. It finds your Blender 5.3, prints what it is about to do, installs, and hash-checks every file.

```
===============================================================
  Cycles on the GPU - AMD gfx803 (RX 470/480/570/580/590, Fury)
  Blender 5.3 x64 - ZLUDA + prebuilt Cycles kernel
===============================================================

Blender   : C:\Program Files\Blender Foundation\Blender 5.3
Version   : 5.3

[1/6] kernel
  backup -> kernel_sm_86.cubin.zst.orig
  wrote  ...\5.3\scripts\addons_core\cycles\lib\kernel_sm_86.cubin.zst
  kernel PTX sha256 OK (96fdfe539b17ff5c...)
...
Done. Open Blender, set the render engine to Cycles, and render.
```

Other switches:

| command | what it does |
|---|---|
| `Setup-Cycles-GPU.exe --check` | report what is installed, change nothing |
| `Setup-Cycles-GPU.exe --uninstall` | restore every file it replaced |
| `Setup-Cycles-GPU.exe --blender "D:\Blender 5.3"` | use a non-default install (or drag the folder onto the exe) |
| `Setup-Cycles-GPU.exe --no-guard` | skip the always-on startup guard |

What it installs:

| file | goes to | why |
|---|---|---|
| `nvcuda.dll` | next to `blender.exe` | ZLUDA 3.9.6, so Blender's CUDA backend exists on this GPU |
| `amd_comgr_2.dll` | next to `blender.exe` | copied out of your own driver (`C:\Windows\System32\amd_comgr.dll`) |
| `kernel_sm_86.cubin.zst` | `5.3\scripts\addons_core\cycles\lib\` | the Cycles kernel, built from Blender's own sources |
| `gpu_guard.py` | `5.3\scripts\startup\` | makes Cycles pick the GPU on every launch, GUI and background |

The first Cycles render after installing waits ~2–3 minutes while ZLUDA JIT-compiles the kernel for
your card. Every render after that is normal speed — the compiled result is cached by kernel hash.

![The published exe run against a stock tree, then uninstalled](images/installer.png)

---

## Option B — manual copy

If you would rather not run an unsigned exe, download
**`ZLUDA-Cycles-5.3-manual.zip`** and copy four files:

```
ZLUDA-Cycles-5.3-manual\
  nvcuda.dll                     ->  <Blender>\nvcuda.dll
  kernel_sm_86.cubin.zst         ->  <Blender>\5.3\scripts\addons_core\cycles\lib\
  gpu_guard.py                   ->  <Blender>\5.3\scripts\startup\
  (one more, from your driver)   ->  <Blender>\amd_comgr_2.dll
```

That last one is a copy of a file you already have:

```powershell
copy "C:\Windows\System32\amd_comgr.dll" "C:\Program Files\Blender Foundation\Blender 5.3\amd_comgr_2.dll"
```

The name has to be `amd_comgr_2.dll` — that is the name ZLUDA 3.9.6 looks for.

Replacing `kernel_sm_86.cubin.zst` overwrites Blender's SASS cubin. Keep a copy first if you care
about being able to go back:

```powershell
copy "...\cycles\lib\kernel_sm_86.cubin.zst" "...\cycles\lib\kernel_sm_86.cubin.zst.orig"
```

`nvcuda.dll` in the zip is ZLUDA 3.9.6 with one 6-byte change (see `nvcuda-PATCHED.txt` in the zip,
and `NOTICE.md`), needed because Blender 5.3 refuses a CUDA driver older than 580 and ZLUDA reports
12040.

---

## Check that it really is on the GPU

Do not trust `scene.cycles.device == 'GPU'` — it is a request, not a fact. Render from the command
line with `--debug-cycles`:

```powershell
& "C:\Program Files\Blender Foundation\Blender 5.3\blender.exe" -b --factory-startup your.blend --debug-cycles
```

You want this line:

```
Path tracing on: AMD Radeon RX590 GME [ZLUDA] (CUDA)
```

Second check: CPU-time accounting. A GPU render shows `RENDER_CPU / RENDER_WALL ≈ 0.8–1.0` because
the process sits blocked on the device; a CPU render sits at 6–9. `tools/verify_gpu.py` does both
checks and exits non-zero if the render was CPU-bound.

---

## When it does not work

| symptom | cause |
|---|---|
| `CUDA driver version 580 or above is required` | `nvcuda.dll` is not next to `blender.exe`, or it is the unpatched one |
| `CUDA device not found` / no CUDA entry in Preferences | `nvcuda.dll` missing, or `amd_comgr_2.dll` missing/wrong name |
| `cuModuleGetFunction ... not found` for every kernel | the kernel slot has a SASS cubin — the PTX was not installed |
| render works but is slow and CPU is at 100% | Cycles fell back to CPU; check the `Path tracing on:` line |
| Blender will not start after installing | start it with `--gpu-backend opengl`; the guard only pins Vulkan when `vulkan-1.dll` exists |

The guard writes one line per launch to `%USERPROFILE%\.cache\blender-gpu-guard.log`, including the
GPU device it found — useful when something silently falls back.
