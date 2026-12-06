"""Set per-kernel launch geometry by editing `.maxntid` in the emitted PTX.

Launch geometry is worth setting, but not worth a rebuild to discover: on this
stack `.maxntid` is what COMGR uses to pick the register budget, and editing the
text is the same experiment as recompiling with a different
`GPU_KERNEL_BLOCK_NUM_THREADS_*` define (verified: identical PTX, identical
timing).

Measured on the RX 590 (1280x960, 8 spp, no denoise) against the isotropic
default of 384 everywhere:

    integrator_shade_surface     384 ->  512   faster
    integrator_intersect_closest 384 -> 1024   faster
    integrator_intersect_shadow  384 -> 1024   faster
    integrator_shade_shadow      384 -> 1024   faster
    integrator_init_from_camera  384 -> 1024   faster
    every other kernel                         left alone (1024 there is slower)

512 threads is not a free parameter: `shade_surface` wants ILP, and COMGR grants
128 VGPRs (8 waves/CU) at <=512 threads but only 84 at 576-768 and 64 at 1024.
Forcing 12 waves with 84 registers measured slower, so the ILP wins.

Usage:
    python retune_launch.py IN_OUT.ptx
    python retune_launch.py IN_OUT.ptx --shade 256 --intersect 512
"""

import argparse
import re

DEFAULT = {
    "integrator_shade_surface": 512,
    "integrator_intersect_closest": 1024,
    "integrator_intersect_shadow": 1024,
    "integrator_shade_shadow": 1024,
    "integrator_init_from_camera": 1024,
}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("ptx", help="PTX file, edited in place")
    ap.add_argument("--shade", type=int, default=None)
    ap.add_argument("--intersect", type=int, default=None)
    ap.add_argument("--shade-shadow", type=int, default=None)
    ap.add_argument("--init", type=int, default=None)
    args = ap.parse_args()

    geometry = dict(DEFAULT)
    if args.shade is not None:
        geometry["integrator_shade_surface"] = args.shade
    if args.intersect is not None:
        geometry["integrator_intersect_closest"] = args.intersect
        geometry["integrator_intersect_shadow"] = args.intersect
    if args.shade_shadow is not None:
        geometry["integrator_shade_shadow"] = args.shade_shadow
    if args.init is not None:
        geometry["integrator_init_from_camera"] = args.init

    path = args.ptx
    with open(path, "r", encoding="utf-8", errors="ignore") as f:
        text = f.read()
    before = len(text)

    for name, value in geometry.items():
        m = re.search(r"\.visible \.entry kernel_gpu_" + re.escape(name) + r"\b", text)
        if not m:
            raise SystemExit("entry not found: " + name)
        nm = text.find(".maxntid", m.end())
        if nm < 0 or nm > m.end() + 4000:
            raise SystemExit("no .maxntid found near " + name)
        line_end = text.find("\n", nm)
        line = text[nm:line_end].strip()
        mm = re.match(r"\.maxntid (\d+), (\d+), (\d+)$", line)
        if not mm:
            raise SystemExit("unexpected .maxntid for %s: %r" % (name, line))
        old = int(mm.group(1))
        text = text[:nm] + (".maxntid %d, %s, %s" % (value, mm.group(2), mm.group(3))) + text[line_end:]
        print("  %-40s %4d -> %4d" % (name, old, value))

    with open(path, "w", encoding="utf-8", newline="") as f:
        f.write(text)
    print("  retuned %s  %d -> %d bytes" % (path.split("\\")[-1], before, len(text)))


if __name__ == "__main__":
    main()
