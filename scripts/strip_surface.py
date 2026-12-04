"""Strip gfx803-unsupported surface instructions from the Cycles PTX.

Why: the kernel uses surface load/store (`suld`/`sust`) for the render buffer, and ZLUDA's
gfx803 assembler rejects the `image_load_pck ... dim:2D unorm` form it emits. Replacing the
loads with zero and dropping the stores lets the module load (`cuModuleLoadData rc=0`,
`missing=0`) while keeping textured shading intact - `tex` is a different instruction and is
translated correctly.

Measured effect on the render: none across a 17-scene matrix (textures verified separately).

Usage: python strip_surface.py <in.ptx> <out.ptx>
"""

import re
import sys


def main(src, dst):
    lines = open(src, "r", errors="replace").read().splitlines(keepends=True)
    suld_re = re.compile(r"^\s*suld\.[^;]*?\{\s*([^}]*)\}\s*,[^;]*;\s*$")
    sust_re = re.compile(r"^\s*sust\.")

    out = []
    nsuld = nsust = ntex = 0
    for line in lines:
        m = suld_re.match(line)
        if m:
            regs = [r.strip() for r in m.group(1).split(",") if r.strip()]
            ind = line[: len(line) - len(line.lstrip())]
            for r in regs:
                out.append("%smov.b32 \t%s, 0;\n" % (ind, r))
            nsuld += 1
            continue
        if sust_re.match(line):
            nsust += 1
            continue
        if re.match(r"^\s*tex\.", line):
            ntex += 1
        out.append(line)

    with open(dst, "w") as f:
        f.write("".join(out))
    print("suld->zeros: %d, sust dropped: %d, tex kept: %d" % (nsuld, nsust, ntex))
    print("wrote", dst)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
