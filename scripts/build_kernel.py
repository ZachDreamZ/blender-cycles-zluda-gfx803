"""Compile the Cycles CUDA kernel to PTX with NVRTC, from Blender's shipped sources.

Targets compute_86 because that is what ZLUDA reports for gfx803 through hipDeviceProp;
the resulting PTX is arch-agnostic enough for ZLUDA to JIT it for gfx803.

Run `prepare_tree.py` first: it fills `src_tree/` with Blender's own `cycles/source`.

Usage:
    python build_kernel.py [--out PATH] [--arch compute_86] [-D NAME=VALUE ...]
"""

import argparse
import ctypes
import glob
import os
import sys

import zl_paths

DEFAULT_OUT = os.path.join(zl_paths.OUT, "cycles_kernel.ptx")


def nvrtc_library(nv_dir):
    cands = [p for p in glob.glob(os.path.join(nv_dir, "nvrtc64_*.dll")) if ".alt" not in p]
    if not cands:
        cands = glob.glob(os.path.join(nv_dir, "libnvrtc.so*"))
    if not cands:
        raise SystemExit("no nvrtc library found in " + nv_dir)

    # prefer the highest version number in the file name
    def key(p):
        digits = "".join(c if c.isdigit() else " " for c in os.path.basename(p)).split()
        return tuple(int(d) for d in digits)
    return sorted(cands, key=key)[-1]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=DEFAULT_OUT)
    ap.add_argument("--arch", default="compute_86")
    ap.add_argument("--fast-math", action="store_true",
                    help="compile with --use_fast_math, as Blender does for its own kernels")
    ap.add_argument("--nvrtc-opt", action="append", default=[],
                    help="extra NVRTC option, e.g. --nvrtc-opt=--prec-div=false")
    ap.add_argument("-D", dest="defs", action="append", default=[])
    args = ap.parse_args()

    if not os.path.isdir(zl_paths.SRC_TREE):
        raise SystemExit("src_tree/ is missing - run prepare_tree.py first")

    nv = zl_paths.nvrtc_dir()
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    os.environ["PATH"] = nv + os.pathsep + os.environ.get("PATH", "")
    if hasattr(os, "add_dll_directory"):
        os.add_dll_directory(nv)
    lib = ctypes.WinDLL(nvrtc_library(nv)) if os.name == "nt" else ctypes.CDLL(nvrtc_library(nv))

    for f in ("nvrtcCreateProgram", "nvrtcCompileProgram", "nvrtcGetPTXSize", "nvrtcGetPTX",
              "nvrtcGetProgramLogSize", "nvrtcGetProgramLog"):
        getattr(lib, f).restype = ctypes.c_int

    def check(rc, what):
        if rc != 0:
            raise RuntimeError("%s rc=%s" % (what, rc))

    kernel_cu = os.path.join(zl_paths.SRC_TREE, "kernel", "device", "cuda", "kernel.cu")
    source = open(kernel_cu, encoding="utf-8").read()
    prog = ctypes.c_void_p()
    check(lib.nvrtcCreateProgram(ctypes.byref(prog), source.encode(), b"kernel.cu", 0, None, None),
          "CreateProgram")

    # NVRTC ships no C++ standard library headers; shim/ supplies the handful Cycles needs.
    opts = [
        "--pre-include=" + os.path.join(zl_paths.SHIM, "stdint.h"),
        "--pre-include=" + os.path.join(zl_paths.SHIM, "climits"),
        "--pre-include=" + os.path.join(zl_paths.SHIM, "type_traits"),
        "-I" + zl_paths.SHIM,
        "-I" + zl_paths.SRC_TREE,
        "-std=c++17",
        "--gpu-architecture=" + args.arch,
        "--device-as-default-execution-space",
        "-D__KERNEL_GPU__",
        "-D__KERNEL_CUDA__",
        "-D__KERNEL_64_BIT__",
        "-DNDEBUG",
        "-diag-suppress=47",
    ]
    if args.fast_math:
        opts.append("--use_fast_math")
    for o in args.nvrtc_opt:
        opts.append(o)
    for d in args.defs:
        opts.append("-D" + d)

    arr = (ctypes.c_char_p * len(opts))(*[o.encode() for o in opts])
    rc = lib.nvrtcCompileProgram(prog, len(opts), arr)

    size = ctypes.c_size_t()
    lib.nvrtcGetProgramLogSize(prog, ctypes.byref(size))
    buf = ctypes.create_string_buffer(size.value + 1)
    lib.nvrtcGetProgramLog(prog, buf)
    text = buf.value.decode(errors="replace")
    print("rc =", rc)
    if text.strip():
        print(text[:4000])
    if rc != 0:
        return rc

    ptx_size = ctypes.c_size_t()
    check(lib.nvrtcGetPTXSize(prog, ctypes.byref(ptx_size)), "GetPTXSize")
    out = ctypes.create_string_buffer(ptx_size.value)
    check(lib.nvrtcGetPTX(prog, out), "GetPTX")
    with open(args.out, "wb") as f:
        f.write(out.raw[:ptx_size.value])
    print("PTX:", args.out, ptx_size.value, "bytes")
    return 0


if __name__ == "__main__":
    sys.exit(main())
