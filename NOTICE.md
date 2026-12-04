# NOTICE

The repository **tree** contains no third-party source and no binaries — it is a build pipeline, an
installer source, and a set of measurements. The **release assets** do contain two binaries, listed
below with their licences and their source.

## Redistributed in release assets

### `nvcuda.dll` — ZLUDA 3.9.6, `rocm5` build

- Upstream: <https://github.com/lshqqytiger/ZLUDA> (a fork of <https://github.com/vosen/ZLUDA>)
- Licence: **Apache-2.0 OR MIT**. Full texts in `third_party/zluda/LICENSE-APACHE` and
  `third_party/zluda/LICENSE-MIT`.
- Change from upstream: two bytes at file offsets `0xB82`–`0xB83`, turning the immediate of
  `cuDriverGetVersion` from `12040` into `13000` so Blender 5.3's "CUDA driver 580 or newer" gate
  accepts the device. Nothing else differs.
  - upstream SHA-256 `83B59574879844184A82737D877B0FDDB5F2951D4B65744E91151A115C250242`
  - patched SHA-256 `2F850F2430177F51ADA12E8AE7B62609BAAEC35E533B98EF86D34079660766F1`
- Reproducible from the pristine upstream DLL with `installer/manual/patch_nvcuda.ps1` (measured:
  produces the patched hash byte-for-byte, and is a no-op on an already patched file).

### `kernel_sm_86.cubin.zst` — the Cycles render kernel

- Derived from **Blender / Cycles**, <https://projects.blender.org/blender/blender>, licence
  **GPL-2.0-or-later**.
- The file name is Blender's; the contents are a zstd-compressed **PTX** module built from the
  Cycles source tree that ships inside Blender 5.3 itself
  (`<Blender>/5.3/scripts/addons_core/cycles/source`), unmodified, with NVRTC targeting
  `compute_86`, then run through two textual PTX rewrites (`scripts/fix_copysign.py`,
  `scripts/strip_surface.py`).
- **Corresponding source.** Because the kernel is a build product of sources you already have, the
  complete corresponding source is:
  1. the Cycles tree inside your own Blender 5.3 install (upstream: the `blender-v5.3.0` tag), and
  2. this repository at the release tag — `scripts/prepare_tree.py`, `scripts/build_kernel.py`,
     `scripts/fix_copysign.py`, `scripts/strip_surface.py`, `shim/`, which define every
     transformation applied, and
  3. the exact build inputs recorded in `docs/EVIDENCE.md`: NVRTC 12.x, `compute_86`, the PTX
     hash `8B25B75FBA6980A1…`, and the compressed hash
     `96FDFE539B17FF5CAC5924EC1BC505BD74079AE766C501C07A749059BC1D2747`.
- `scripts/build_kernel.py` is deterministic against a fixed NVRTC: re-running it reproduces the
  released file byte-for-byte (measured, `IDENTICAL True`).

The kernel is not a Blender modification. It replaces one data file inside the install, with the
shipped SASS cubin kept beside it as `.orig` so it can be restored.

## Not redistributed

- **AMD HIP / comgr** — `amd_comgr_2.dll` is a byte-identical copy of `amd_comgr.dll` from the
  installed AMD driver. Both install paths copy it from `C:\Windows\System32` on the user's own
  machine; it is never shipped.
- **NVIDIA CUDA NVRTC** — used at build time to compile the kernel.
- **Blender** — no Blender binary or source file is shipped or modified.

## Images

The comparison images in `docs/images/` are renders produced by this pipeline on the author's
machine, plus their CPU references, labelled with the measured numbers they illustrate.
