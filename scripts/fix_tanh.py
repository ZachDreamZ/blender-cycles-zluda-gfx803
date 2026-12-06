"""Replace `tanh.approx.f32 d, x` with an ex2-based expansion ZLUDA can parse.

ZLUDA's PTX front end drops the entire module when it meets `tanh.approx.f32`
(proven with a 268-byte repro: `cuModuleLoadData` rc=0, `cuModuleGetFunction`
rc=500 for every symbol). gfx803 has no tanh translation, so the instruction is
rewritten as

    tanh(x) = (e^(2x) - 1) / (e^(2x) + 1)

using `ex2.approx` (on 2x*log2(e)) plus `div.approx`, both of which the kernel
already uses everywhere and which render correctly on this backend.

Why it is needed even though the scene has no tanh: Cycles' Principled BSDF
compiles a tanh path into the closures, so the emitted PTX contains one
`tanh.approx.f32`. Without this step the module loads but resolves zero symbols.

Usage:
    python fix_tanh.py in.ptx out.ptx
"""

import math
import re
import struct
import sys

# 2*log2(e), as the f32 bit pattern used by PTX float literals.
TWO_LOG2E = struct.unpack("<I", struct.pack("<f", 2.0 * math.log2(math.e)))[0]
LIT = "0f%08X" % TWO_LOG2E


def fix_block(block):
    if "tanh.approx" not in block:
        return block, 0
    m = re.search(r"\.reg \.f32\s+%f<(\d+)>;", block)
    if not m:
        raise SystemExit("no .reg .f32 in a block that uses tanh")
    n = int(m.group(1))
    regline = m.group(0)
    lines = block.split("\n")
    out = []
    count = 0
    for line in lines:
        t = re.match(r"(\s*)tanh\.approx\.f32\s+(%f\d+)\s*,\s*(%f\d+)\s*;\s*$", line)
        if not t:
            out.append(line)
            continue
        ind, d, x = t.group(1), t.group(2), t.group(3)
        tmp = "%%f%d" % n
        den = "%%f%d" % (n + 1)
        n += 2
        out.append("%smul.f32 \t%s, %s, %s;" % (ind, tmp, x, LIT))
        out.append("%sex2.approx.f32 \t%s, %s;" % (ind, tmp, tmp))
        out.append("%sadd.f32 \t%s, %s, 0f3F800000;" % (ind, den, tmp))
        out.append("%ssub.f32 \t%s, %s, 0f3F800000;" % (ind, d, tmp))
        out.append("%sdiv.approx.f32 \t%s, %s, %s;" % (ind, d, d, den))
        count += 1
    if not count:
        return block, 0
    newblock = "\n".join(out)
    newblock = newblock.replace(regline, ".reg .f32 \t%%f<%d>;" % n, 1)
    return newblock, count


def main(src, dst):
    raw = open(src, "rb").read().decode("utf-8", "replace").replace("\r\n", "\n")
    lines = raw.split("\n")
    out = []
    i, n = 0, len(lines)
    total = 0
    while i < n:
        l = lines[i]
        if l.startswith(".func") or l.startswith(".visible .entry") or l.startswith(".entry"):
            j = i
            while j < n and lines[j].strip() != "}":
                j += 1
            block = "\n".join(lines[i:j + 1])
            fixed, c = fix_block(block)
            out.append(fixed)
            total += c
            i = j + 1
        else:
            out.append(l)
            i += 1
    text = "\n".join(out)
    open(dst, "wb").write(text.encode())
    print("tanh replaced:", total, "bytes", len(text))
    left = text.count("tanh.approx")
    print("residual tanh.approx:", left)
    if left:
        raise SystemExit("residual tanh remains")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
