"""Resolve the paths this toolkit needs, without hard-coding one machine.

Environment variables (all optional):
    BLENDER_DIR   Blender install root, e.g. "C:\\Program Files\\Blender Foundation\\Blender 5.3"
    NVRTC_DIR     directory containing nvrtc64_120_0.dll (and nvrtc-builtins*)
    CYCLES_SOURCE Blender's cycles/source tree, if you want to point at it explicitly

Everything else is derived from the repository layout.
"""

import glob
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)

SHIM = os.path.join(ROOT, "shim")
SRC_TREE = os.path.join(ROOT, "src_tree")
OUT = os.path.join(ROOT, "out")


def _version_dir(blender_dir):
    best = None
    for name in os.listdir(blender_dir):
        p = os.path.join(blender_dir, name)
        if not os.path.isdir(p):
            continue
        parts = name.split(".")
        if len(parts) == 2 and all(x.isdigit() for x in parts):
            key = tuple(int(x) for x in parts)
            if best is None or key > best[0]:
                best = (key, name)
    return best[1] if best else None


def blender_dir():
    env = os.environ.get("BLENDER_DIR")
    if env:
        return env
    for pattern in (r"C:\Program Files\Blender Foundation\Blender *",
                    r"C:\Program Files\Blender Foundation\Blender*",
                    "/usr/share/blender*",
                    "/opt/blender*"):
        hits = sorted(glob.glob(pattern))
        if hits:
            return hits[-1]
    raise SystemExit("BLENDER_DIR is not set and no Blender install was found in the usual places.\n"
                     "Set it to the folder that contains blender.exe.")


def blender_executable(bl=None):
    bl = bl or blender_dir()
    for name in ("blender.exe", "blender"):
        p = os.path.join(bl, name)
        if os.path.exists(p):
            return p
    raise SystemExit("blender executable not found under " + bl)


def blender_python(bl=None):
    """Blender's bundled Python, which is the one that has zstandard available."""
    bl = bl or blender_dir()
    ver = _version_dir(bl)
    if not ver:
        raise SystemExit("could not find the version folder (e.g. 5.3) under " + bl)
    for rel in (("python", "bin", "python.exe"), ("python", "bin", "python3"),
                ("python", "bin", "python")):
        p = os.path.join(bl, ver, *rel)
        if os.path.exists(p):
            return p
    raise SystemExit("Blender's bundled python not found under " + os.path.join(bl, ver))


def cycles_source(bl=None):
    env = os.environ.get("CYCLES_SOURCE")
    if env:
        return env
    bl = bl or blender_dir()
    ver = _version_dir(bl)
    if not ver:
        raise SystemExit("could not find the version folder (e.g. 5.3) under " + bl)
    p = os.path.join(bl, ver, "scripts", "addons_core", "cycles", "source")
    if not os.path.isdir(p):
        raise SystemExit("Cycles sources not found at " + p +
                         "\nThey ship with Blender under <version>/scripts/addons_core/cycles/source.")
    return p


def cycles_lib(bl=None):
    bl = bl or blender_dir()
    ver = _version_dir(bl)
    return os.path.join(bl, ver, "scripts", "addons_core", "cycles", "lib")


def nvrtc_dir():
    """Directory holding nvrtc64_120_0.dll."""
    env = os.environ.get("NVRTC_DIR")
    if env:
        if os.path.isdir(env) and (glob.glob(os.path.join(env, "nvrtc64_120_0.dll")) or
                                   glob.glob(os.path.join(env, "libnvrtc.so"))):
            return env
        # A stale NVRTC_DIR (e.g. a pip wheel unpacked under %TEMP%) must not
        # shadow a working install; fall through to auto-discovery instead of
        # failing later inside add_dll_directory.
        print("warning: NVRTC_DIR=%s does not contain NVRTC, ignoring it" % env,
              file=sys.stderr)
    cands = []
    cuda_path = os.environ.get("CUDA_PATH")
    if cuda_path:
        cands += glob.glob(os.path.join(cuda_path, "bin"))
    cands += sorted(glob.glob(r"C:\Program Files\NVIDIA GPU Computing Toolkit\CUDA\v*\bin"))
    cands += glob.glob(os.path.join(sys.prefix, "Lib", "site-packages", "nvidia", "cuda_nvrtc", "bin"))
    cands += glob.glob(os.path.join(sys.prefix, "lib", "python*", "site-packages", "nvidia",
                                    "cuda_nvrtc", "bin"))
    for c in cands:
        if os.path.exists(os.path.join(c, "nvrtc64_120_0.dll")) or \
           os.path.exists(os.path.join(c, "libnvrtc.so")):
            return c
    raise SystemExit("NVRTC not found. Set NVRTC_DIR to the folder containing nvrtc64_120_0.dll\n"
                    "(part of the CUDA toolkit, or the `nvidia-cuda-nvrtc-cu12` pip package).")
