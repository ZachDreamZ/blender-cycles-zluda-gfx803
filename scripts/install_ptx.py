"""Install a PTX kernel into Blender's Cycles kernel slot, zstd-compressed.

Blender's `kernel_sm_86.cubin.zst` is handed to `cuModuleLoadData` verbatim, and with ZLUDA
sitting next to blender.exe that call accepts PTX as well as SASS cubins. The original file is
kept once as `.orig`.

Usage: python install_ptx.py [ptx_path]
"""

import os
import subprocess
import sys

import zl_paths


def compress(ptx, target):
    import zstandard  # noqa: F401  (raises ImportError when this is not Blender's python)

    raw = open(ptx, "rb").read()
    out = zstandard.ZstdCompressor(level=10).compress(raw)
    open(target, "wb").write(out)
    print("compressed %d -> %d" % (len(raw), len(out)))


def main():
    lib = zl_paths.cycles_lib()
    target = os.path.join(lib, "kernel_sm_86.cubin.zst")
    backup = target + ".orig"

    if not os.path.exists(target):
        raise SystemExit("kernel slot not found: " + target)

    if not os.path.exists(backup):
        with open(target, "rb") as s, open(backup, "wb") as d:
            d.write(s.read())
        print("backup:", backup, os.path.getsize(backup))

    here = os.path.dirname(os.path.abspath(__file__))
    ptx = sys.argv[1] if len(sys.argv) > 1 else os.path.join(zl_paths.OUT, "cycles_kernel.final.ptx")
    if not os.path.exists(ptx):
        raise SystemExit("PTX not found: " + ptx)

    # zstandard lives in Blender's python, which may not be the interpreter running this file.
    try:
        import zstandard  # noqa: F401
        compress(ptx, target)
    except ImportError:
        bp = zl_paths.blender_python()
        code = ("import sys, zstandard;"
                "raw=open(sys.argv[1],'rb').read();"
                "out=zstandard.ZstdCompressor(level=10).compress(raw);"
                "open(sys.argv[2],'wb').write(out);"
                "print('compressed %d -> %d' % (len(raw), len(out)))")
        r = subprocess.run([bp, "-c", code, ptx, target], capture_output=True, text=True)
        print(r.stdout.strip(), r.stderr.strip()[:300])
        if r.returncode != 0:
            raise SystemExit("compression failed")

    print("installed:", target, os.path.getsize(target), "bytes")


if __name__ == "__main__":
    main()
