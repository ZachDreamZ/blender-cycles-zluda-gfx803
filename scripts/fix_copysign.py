"""Rewrite PTX `copysign.f32` into exact, gfx803-safe bit operations.

Why this exists
---------------
ZLUDA's gfx803 backend cannot translate `copysign.f32`. It does not merely miscompute: the whole
module fails to resolve, and every `cuModuleGetFunction` returns 500 (NOT_FOUND) while
`cuModuleLoadData` still reports success. A Cycles kernel containing a single `copysign` is
therefore unusable, and Cycles silently falls back to the CPU.

The rewrite has to be exact, and there is a trap: **PTX operand order is the reverse of CUDA C.**
C is `copysignf(magnitude, sign_source)`; PTX is `copysign.f32 d, sign_source, magnitude`.
NVRTC emits `copysign.f32 d, (-nx), t` for `copysignf(t, -nx)`.

Get that backwards and the sequence computes `a + |a|`: negative inputs collapse to 0, positive
ones double. In Cycles this shows up as smooth-shaded normals collapsing to (0,0,±1), because
`util/types_normal.h::packed_normal::decode()` is the only consumer of copysign and flat shading
goes through `triangle_normal()` instead.

The sequence below (abs/neg/mov/setp/selp, sign source first) was verified against a Python
reference with `tools/gputest.py`: 136/136 cases, max component error 0.000000.

Usage: python fix_copysign.py <in.ptx> <out.ptx>
"""

import re
import sys

CS = re.compile(r"^(\s*)copysign\.f32\s+%(\w+),\s*%(\w+),\s*%(\w+);\s*$")
OPEN = re.compile(r"^\s*(?:\.visible\s+\.entry|\.func|\.visible\s+\.func)")

DECL = "\t.reg .b32 %zl_s<2>;\n\t.reg .f32 %zl_f<2>;\n\t.reg .pred %zl_p<2>;\n"


def main(src, dst):
    lines = open(src, "r", errors="replace").read().splitlines(keepends=True)
    out = []
    fixes = 0

    # Registers must be declared once per function body, before first use.
    need = [False] * len(lines)
    depth = 0
    cur_open = None
    cur_open_body = None
    for idx, line in enumerate(lines):
        if OPEN.match(line) and cur_open is None:
            cur_open = idx
        if cur_open is not None and "{" in line and depth == 0:
            depth = line.count("{") - line.count("}")
            cur_open_body = idx
            continue
        if depth > 0:
            if CS.match(line):
                need[cur_open_body] = True
            depth += line.count("{") - line.count("}")
            if depth <= 0:
                cur_open = None
                depth = 0

    for idx, line in enumerate(lines):
        if need[idx]:
            out.append(line)
            out.append(DECL)
            continue
        m = CS.match(line)
        if m:
            ind, d, sign, mag = m.groups()
            out.append("%sabs.f32   \t%%zl_f0, %%%s;\n" % (ind, mag))
            out.append("%sneg.f32   \t%%zl_f1, %%zl_f0;\n" % ind)
            out.append("%smov.b32   \t%%zl_s0, %%%s;\n" % (ind, sign))
            out.append("%ssetp.lt.s32\t%%zl_p0, %%zl_s0, 0;\n" % ind)
            out.append("%sselp.f32  \t%%%s, %%zl_f1, %%zl_f0, %%zl_p0;\n" % (ind, d))
            fixes += 1
            continue
        out.append(line)

    text = "".join(out).replace("\x00", "")
    if not text.endswith("\n"):
        text += "\n"
    with open(dst, "w", newline="") as f:
        f.write(text)
    print("rewritten copysign.f32:", fixes, "->", dst)
    print("size:", len(text))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
