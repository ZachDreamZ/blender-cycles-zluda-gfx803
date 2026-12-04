Cycles on the GPU for AMD gfx803 (Polaris / Fiji) - Blender 5.3 x64, Windows
===========================================================================

Four files, copied by hand. Nothing is installed, nothing is registered, and undoing it means
deleting the four files (plus putting back the one Blender kernel you replace).

Supported: Blender 5.3.x, 64-bit, Windows 10/11, on an AMD gfx803 card:
  RX 470 / 480 / 570 / 580 / 590, RX 550 / 560, R9 Fury / Nano.

The Cycles kernel is tied to Blender's minor version. Do not use this with 5.2 or 5.4.

You need the AMD Adrenalin driver installed first. It supplies amd_comgr.dll, Vulkan and the HIP
runtime; none of that is in this zip.

---------------------------------------------------------------------------

WHERE THE FILES GO
------------------

  nvcuda.dll               ->  <Blender>\nvcuda.dll
  kernel_sm_86.cubin.zst   ->  <Blender>\5.3\scripts\addons_core\cycles\lib\
  gpu_guard.py             ->  <Blender>\5.3\scripts\startup\
  amd_comgr_2.dll          ->  <Blender>\amd_comgr_2.dll

<Blender> is normally

  C:\Program Files\Blender Foundation\Blender 5.3

Copying into Program Files needs administrator rights: open Explorer, and let it elevate when it
asks. Or run these four lines in an elevated PowerShell (adjust the path if yours is elsewhere):

  $b = "C:\Program Files\Blender Foundation\Blender 5.3"

  copy "$b\5.3\scripts\addons_core\cycles\lib\kernel_sm_86.cubin.zst" `
       "$b\5.3\scripts\addons_core\cycles\lib\kernel_sm_86.cubin.zst.orig"

  copy nvcuda.dll             "$b\nvcuda.dll"
  copy kernel_sm_86.cubin.zst "$b\5.3\scripts\addons_core\cycles\lib\kernel_sm_86.cubin.zst"
  copy gpu_guard.py           "$b\5.3\scripts\startup\gpu_guard.py"

  copy "C:\Windows\System32\amd_comgr.dll" "$b\amd_comgr_2.dll"

That last line is the one people miss. It is a copy of a file your driver already installed;
ZLUDA 3.9.6 looks for it under the name amd_comgr_2.dll, next to blender.exe. Do not rename
anything else, and do not copy the .orig file into place by accident.

---------------------------------------------------------------------------

WHAT EACH FILE DOES
-------------------

  nvcuda.dll               ZLUDA: translates Blender's CUDA calls into HIP so the CUDA backend
                           exists on a card that has no CUDA. It is upstream ZLUDA with two
                           bytes changed so the reported driver version (12040) passes
                           Blender's "580 or newer" gate. See nvcuda-PATCHED.txt.

  kernel_sm_86.cubin.zst   The Cycles kernel, built from Blender's own Cycles sources with
                           NVRTC. The shipped kernel is SASS, which ZLUDA cannot read; this one
                           is PTX, which it can. Same file name, so Blender loads it as usual.

  gpu_guard.py             Optional. A startup script that makes Cycles pick the GPU on every
                           launch - GUI and `blender -b` alike - even in a .blend saved with
                           device = CPU. Delete it if you would rather choose by hand.

  amd_comgr_2.dll          HIP's code-object compiler, renamed for ZLUDA. A copy of your
                           driver's own amd_comgr.dll.

---------------------------------------------------------------------------

FIRST RENDER
------------

The first Cycles render waits roughly 2-3 minutes. ZLUDA is compiling the kernel for your card
through HIP, once. Every render after that is normal speed: the result is cached per kernel hash
in %LOCALAPPDATA%\ZLUDA (delete that folder to force a rebuild, e.g. after a driver update).

---------------------------------------------------------------------------

IS IT REALLY ON THE GPU?
------------------------

Do not trust scene.cycles.device == 'GPU'. That is a request, not a fact. Render from a command
prompt with --debug-cycles and look for this line:

  Path tracing on: AMD Radeon RX590 GME [ZLUDA] (CUDA)

Your card's name will differ; the "(CUDA)" will not. If it says "Path tracing on: CPU", the
kernel did not load - check the four file locations above.

A second, independent signal: CPU time. A GPU render shows almost no CPU time relative to wall
time because the process sits blocked on the device, while a CPU render burns a core per thread.

---------------------------------------------------------------------------

UNDO
----

Delete nvcuda.dll, amd_comgr_2.dll and gpu_guard.py from the Blender folder, then

  move /y "<Blender>\5.3\scripts\addons_core\cycles\lib\kernel_sm_86.cubin.zst.orig" `
          "<Blender>\5.3\scripts\addons_core\cycles\lib\kernel_sm_86.cubin.zst"

Blender is back to stock: EEVEE and Workbench as before, Cycles on the CPU.

---------------------------------------------------------------------------

TROUBLESHOOTING
---------------

  "CUDA driver version 580 or above is required"
      nvcuda.dll is not next to blender.exe, or it is the unpatched one.

  No CUDA entry in Preferences > System, or "CUDA device not found"
      nvcuda.dll missing, or amd_comgr_2.dll missing / wrong name.

  "cuModuleGetFunction ... not found" for every kernel
      The kernel slot still holds the SASS cubin - the PTX was not copied over it.

  Renders, but the CPU is at 100% and it is slow
      Cycles fell back to CPU. Check the "Path tracing on:" line.

  Blender will not start after copying these files
      Start it with  blender.exe --gpu-backend opengl  and delete gpu_guard.py. The guard only
      pins Vulkan when vulkan-1.dll is present, but a broken Vulkan install can still hang.

  Render is correct but slower than expected
      Normal for this path. ZLUDA pays a translation cost, and Cycles here runs on a card with
      no hardware ray tracing. Expect 1.1-3.7x faster wall clock than CPU, and 15-32x less CPU
      time per frame. The second number is the real win: it is what lets several renders run
      at once.

---------------------------------------------------------------------------

CREDITS / LICENCES
------------------

  ZLUDA 3.9.6 (rocm5)      lshqqytiger/ZLUDA, Apache-2.0 OR MIT. nvcuda.dll is redistributed
                           here unmodified apart from the two-byte version patch.
  Cycles kernel            Built from Blender's Cycles sources, GPL-2.0-or-later. The complete
                           corresponding source is the Cycles tree shipped in your own Blender
                           install (5.3\scripts\addons_core\cycles\source) plus the rewrite
                           scripts and the exact NVRTC command line published in the repository
                           this zip came from: github.com/ZachDreamZ/blender-cycles-zluda-gfx803
  amd_comgr_2.dll          Not distributed here. Copied from your AMD driver at install time.

No Blender binary is modified; the four files are added, and one kernel file is replaced with a
backup kept beside it.
