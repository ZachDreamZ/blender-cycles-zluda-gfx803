# NOTICE

This repository is a build pipeline and a set of measurements. It contains no third-party source
code and no binaries.

It is written against, and was tested with:

- **Blender / Cycles** — <https://projects.blender.org/blender/blender>
  The kernel is compiled from the Cycles sources that ship inside your Blender install
  (`<version>/scripts/addons_core/cycles/source`), without modification. Those sources are
  GPL-2.0-or-later and are not redistributed here; `prepare_tree.py` copies them out of your own
  install at build time.
- **ZLUDA** — <https://github.com/vosen/ZLUDA>, Apache-2.0 / MIT. Not redistributed here; install
  release 3.9.6 (`rocm5` build) yourself. `patch_nvcuda.py` modifies your own copy of the DLL and
  keeps a `.orig` backup.
- **AMD HIP / comgr** — runtime redistributed with the AMD driver. Not redistributed here.
- **NVIDIA CUDA NVRTC** — used to compile the kernel; redistributable package from NVIDIA. Not
  redistributed here.

The comparison images in `docs/images/` are renders produced by this pipeline on the author's
machine, plus their CPU references.
