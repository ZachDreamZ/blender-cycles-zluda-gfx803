"""A driver-level oracle for this GPU: run a tiny CUDA kernel through ZLUDA and read results back.

Why this exists
---------------
Debugging a translated kernel through a renderer is slow: each idea costs a Blender launch, a
kernel rebuild (~90 s) and a JIT (~150 s). This harness compiles a few lines of CUDA with NVRTC,
loads them through the same `nvcuda.dll` (ZLUDA) that Blender uses, launches on the GPU, and diffs
the output against a Python reference. Iteration is seconds, and a mistake in the harness cannot
hide behind a renderer.

It is what found the `copysign` operand-order bug: the renderer only said "smooth normals look
wrong"; this said "132 of 136 cases wrong, worst case decodes to (0,0,-1)".

Usage
-----
    python gputest.py <kernel.cu> <out.ptx> [RAW] [SAFE] [NAME=VALUE ...]

The .cu must define `__global__ void dec(const unsigned int *in, float *out, int n)`, writing 8
floats per input (see dec.cu in this folder for the example). `RAW` skips the copysign rewrite;
`SAFE` compiles a variant without copysign at all. Any other argument is passed as -DNAME=VALUE.

The module also exposes `Cuda`, `encode()` and `ref_decode()` for use as a library.
"""

import ctypes
import math
import os
import random
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "scripts"))
import zl_paths  # noqa: E402

BL = zl_paths.blender_dir()
NV = zl_paths.nvrtc_dir()
FIXCS = os.path.join(os.path.dirname(HERE), "scripts", "fix_copysign.py")

os.environ["PATH"] = BL + os.pathsep + NV + os.pathsep + os.environ.get("PATH", "")
if hasattr(os, "add_dll_directory"):
    os.add_dll_directory(BL)
    os.add_dll_directory(NV)


def compile_ptx(src, out, defs=()):
    import glob
    cands = [p for p in glob.glob(os.path.join(NV, "nvrtc64_*.dll")) if ".alt" not in p]
    if not cands:
        raise SystemExit("nvrtc64_*.dll not found in " + NV)
    lib = ctypes.WinDLL(cands[0])
    for f in ("nvrtcCreateProgram", "nvrtcCompileProgram", "nvrtcGetPTXSize", "nvrtcGetPTX",
              "nvrtcGetProgramLogSize", "nvrtcGetProgramLog"):
        getattr(lib, f).restype = ctypes.c_int

    prog = ctypes.c_void_p()
    text = open(src, encoding="utf-8").read()
    rc = lib.nvrtcCreateProgram(ctypes.byref(prog), text.encode(), b"k.cu", 0, None, None)
    if rc != 0:
        raise RuntimeError("CreateProgram rc=%d" % rc)

    opts = ["--gpu-architecture=compute_86", "-std=c++17", "-diag-suppress=47"]
    opts += ["-D" + d for d in defs]
    arr = (ctypes.c_char_p * len(opts))(*[o.encode() for o in opts])
    rc = lib.nvrtcCompileProgram(prog, len(opts), arr)

    sz = ctypes.c_size_t()
    lib.nvrtcGetProgramLogSize(prog, ctypes.byref(sz))
    buf = ctypes.create_string_buffer(sz.value + 1)
    lib.nvrtcGetProgramLog(prog, buf)
    log = buf.value.decode(errors="replace")
    if log.strip():
        print("NVRTC:", log[:1500])
    print("nvrtc rc", rc)
    if rc != 0:
        raise RuntimeError("compile failed")

    n = ctypes.c_size_t()
    lib.nvrtcGetPTXSize(prog, ctypes.byref(n))
    b = ctypes.create_string_buffer(n.value)
    lib.nvrtcGetPTX(prog, b)
    open(out, "wb").write(b.raw[:n.value])
    print("ptx", out, n.value)
    return out


class Cuda:
    """Minimal driver API wrapper around the ZLUDA nvcuda.dll."""

    def __init__(self):
        self.lib = ctypes.WinDLL(os.path.join(BL, "nvcuda.dll"))
        self._fn("cuInit")
        self._fn("cuDeviceGet")
        self._fn("cuCtxCreate_v2")
        self._fn("cuCtxCreate")
        self._fn("cuModuleLoadData", [ctypes.c_void_p, ctypes.c_char_p])
        self._fn("cuModuleGetFunction", [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_char_p])
        self._fn("cuMemAlloc_v2", [ctypes.c_void_p, ctypes.c_size_t])
        self._fn("cuMemAlloc", [ctypes.c_void_p, ctypes.c_size_t])
        self._fn("cuMemcpyHtoD_v2", [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t])
        self._fn("cuMemcpyDtoH_v2", [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_size_t])
        self._fn("cuLaunchKernel", [ctypes.c_void_p, ctypes.c_uint, ctypes.c_uint, ctypes.c_uint,
                                    ctypes.c_uint, ctypes.c_uint, ctypes.c_uint, ctypes.c_uint,
                                    ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p])
        self._fn("cuCtxSynchronize")
        self._fn("cuGetErrorString")

        print("cuInit", self.lib.cuInit(0))
        self.dev = ctypes.c_int()
        print("cuDeviceGet", self.lib.cuDeviceGet(ctypes.byref(self.dev), 0), self.dev.value)
        self.ctx = ctypes.c_void_p()
        if hasattr(self.lib, "cuCtxCreate_v2"):
            r = self.lib.cuCtxCreate_v2(ctypes.byref(self.ctx), 0, self.dev)
        else:
            r = self.lib.cuCtxCreate(ctypes.byref(self.ctx), 0, self.dev)
        print("cuCtxCreate", r, self.ctx.value)
        self.mod = ctypes.c_void_p()

    def _fn(self, name, argtypes=None):
        try:
            f = getattr(self.lib, name)
        except AttributeError:
            return None
        if argtypes:
            f.argtypes = argtypes
        f.restype = ctypes.c_int
        return f

    def err(self, rc):
        s = ctypes.c_char_p()
        try:
            self.lib.cuGetErrorString(rc, ctypes.byref(s))
            return "%d %s" % (rc, s.value.decode() if s.value else "")
        except Exception:
            return str(rc)

    def load(self, ptx_path, fname="dec"):
        data = open(ptx_path, "rb").read() + b"\x00"
        r = self.lib.cuModuleLoadData(ctypes.byref(self.mod), data)
        print("cuModuleLoadData", self.err(r))
        if r != 0:
            raise RuntimeError("module load failed")
        fn = ctypes.c_void_p()
        r = self.lib.cuModuleGetFunction(ctypes.byref(fn), self.mod, fname.encode())
        print("cuModuleGetFunction", self.err(r))
        if r != 0:
            raise RuntimeError("symbol not found (this is what a stray copysign looks like)")
        self.fn = fn
        return fn

    def run_dec(self, values):
        """Run the reference `dec` kernel: one uint32 in, eight floats out per item."""
        n = len(values)
        inbuf = (ctypes.c_uint32 * n)(*values)
        din = ctypes.c_void_p()
        dout = ctypes.c_void_p()
        assert self.lib.cuMemAlloc_v2(ctypes.byref(din), n * 4) == 0
        assert self.lib.cuMemAlloc_v2(ctypes.byref(dout), n * 32) == 0
        self.lib.cuMemcpyHtoD_v2(din, inbuf, n * 4)

        ni = ctypes.c_int(n)
        params = (ctypes.c_void_p * 3)(ctypes.c_void_p(ctypes.addressof(din)),
                                       ctypes.c_void_p(ctypes.addressof(dout)),
                                       ctypes.c_void_p(ctypes.addressof(ni)))
        bx, gx = 64, (n + 63) // 64
        r = self.lib.cuLaunchKernel(self.fn, gx, 1, 1, bx, 1, 1, 0, None, params, None)
        if r != 0:
            print("cuLaunchKernel", self.err(r))
        r = self.lib.cuCtxSynchronize()
        if r != 0:
            print("cuCtxSynchronize", self.err(r))
        out = (ctypes.c_float * (n * 8))()
        r = self.lib.cuMemcpyDtoH_v2(out, dout, n * 32)
        if r != 0:
            print("cuMemcpyDtoH", self.err(r))
        return [list(out[8 * i:8 * i + 8]) for i in range(n)]


def encode(nx, ny, nz):
    """Reference octahedral encoder, so the test can feed realistic packed normals."""
    mu = (1 << 16) - 1
    hmu = mu / 2.0
    inv = 1.0 / (abs(nx) + abs(ny) + abs(nz) + 1e-6)
    vx, vy = nx * inv, ny * inv
    wrapx = (1.0 - abs(vy)) * (1.0 if vx >= 0 else -1.0)
    wrapy = (1.0 - abs(vx)) * (1.0 if vy >= 0 else -1.0)
    if nz < 0.0:
        vx, vy = wrapx, wrapy
    dx = int(max(0.0, min(float(mu), vx * hmu + (hmu + 0.5))))
    dy = int(max(0.0, min(float(mu), vy * hmu + (hmu + 0.5))))
    return (dx | (dy << 16)) & 0xFFFFFFFF


def ref_decode(nx, ny, nz):
    """Reference octahedral decoder, matching Blender's packed_normal::decode()."""
    mu = 65535
    hmu = mu / 2.0
    s = abs(nx) + abs(ny) + abs(nz) + 1e-6
    ox, oy = nx / s, ny / s
    if nz < 0.0:
        ox, oy = ((1.0 - abs(oy)) * (1.0 if ox >= 0 else -1.0),
                  (1.0 - abs(ox)) * (1.0 if oy >= 0 else -1.0))
    dx = int(max(0.0, min(float(mu), ox * hmu + (hmu + 0.5))))
    dy = int(max(0.0, min(float(mu), oy * hmu + (hmu + 0.5))))
    qx = dx * 2.0 / mu - 1.0
    qy = dy * 2.0 / mu - 1.0
    qz = 1.0 - abs(qx) - abs(qy)
    t = max(-qz, 0.0)
    qx += (-t if qx >= 0 else t)
    qy += (-t if qy >= 0 else t)
    ln = math.sqrt(qx * qx + qy * qy + qz * qz)
    return [qx / ln, qy / ln, qz / ln]


if __name__ == "__main__":
    src = sys.argv[1]
    ptx = sys.argv[2]
    defs = sys.argv[3:]
    raw = "RAW" in defs
    defs = [d for d in defs if d != "RAW"]
    compile_ptx(src, ptx, defs)
    if not raw and "SAFE" not in defs:
        subprocess.run([sys.executable, FIXCS, ptx, ptx.replace(".ptx", ".cs.ptx")], check=True)
        ptx = ptx.replace(".ptx", ".cs.ptx")

    cu = Cuda()
    cu.load(ptx)

    random.seed(7)
    ns = []
    for _ in range(128):
        v = [random.gauss(0, 1) for _ in range(3)]
        ln = math.sqrt(sum(x * x for x in v))
        ns.append([x / ln for x in v])
    for a in ((1, 0, 0), (0, 1, 0), (0, 0, 1), (0, 0, -1),
              (0.5773503, 0.5773503, 0.5773503), (0.5773503, 0.5773503, -0.5773503),
              (0.0, 0.7071, -0.7071), (0.0, 0.7071, 0.7071)):
        ns.append(list(a))

    vals = [encode(*v) for v in ns]
    res = cu.run_dec(vals)

    worst = 0.0
    worst_v = None
    bad = 0
    for v, r in zip(ns, res):
        exp = ref_decode(*v)
        got = [r[4] / r[7], r[5] / r[7], r[6] / r[7]]
        e = max(abs(exp[i] - got[i]) for i in range(3))
        if e > 1e-3:
            bad += 1
        if e > worst:
            worst = e
            worst_v = (v, exp, got)
    print("cases %d  mismatched %d  worst component error %.6f" % (len(ns), bad, worst))
    if worst_v:
        print("  in", [round(x, 3) for x in worst_v[0]])
        print("  exp", [round(x, 4) for x in worst_v[1]])
        print("  got", [round(x, 4) for x in worst_v[2]])
