"""Patch nvcuda.dll (ZLUDA) so Blender accepts it as a new-enough CUDA driver.

Blender 5.3 refuses a CUDA device whose driver reports less than 580. ZLUDA 3.9.6 answers
cuDriverGetVersion with 12040, so the device is rejected before it is ever used.

The function compiles to a single `mov dword ptr [rcx], imm32`:

    12040 -> c7 01 08 2f 00 00
    13000 -> c7 01 c8 32 00 00

The pattern occurs exactly once in the 10.3 MB release DLL, so it is found by content rather than
by a hard-coded file offset. A `.orig` backup is written once.

Usage: python patch_nvcuda.py [path\\to\\nvcuda.dll]
       (default: nvcuda.dll next to blender.exe)
"""

import os
import shutil
import sys

import zl_paths

OLD = bytes([0xC7, 0x01, 0x08, 0x2F, 0x00, 0x00])   # cuDriverGetVersion writes 12040
NEW = bytes([0xC7, 0x01, 0xC8, 0x32, 0x00, 0x00])   # ... rewritten to 13000


def count(hay, needle):
    n = 0
    first = -1
    start = 0
    while True:
        i = hay.find(needle, start)
        if i < 0:
            break
        n += 1
        if n == 1:
            first = i
        start = i + 1
    return n, first


def main():
    if len(sys.argv) > 1:
        path = sys.argv[1]
    else:
        path = os.path.join(zl_paths.blender_dir(), "nvcuda.dll")

    if not os.path.exists(path):
        raise SystemExit("nvcuda.dll not found: " + path)

    data = bytearray(open(path, "rb").read())
    n_new, at = count(data, NEW)
    n_old, at_old = count(data, OLD)

    print("file    :", path, len(data), "bytes")
    print("patched :", n_new, "at 0x%X" % at if at >= 0 else "")
    print("original:", n_old, "at 0x%X" % at_old if at_old >= 0 else "")

    if n_new == 1 and n_old == 0:
        print("already patched (reports 13000) - nothing to do")
        return 0
    if n_old != 1 or n_new != 0:
        raise SystemExit("expected exactly one original pattern and no patched one; "
                         "this is not the ZLUDA 3.9.6 release build")

    backup = path + ".orig"
    if not os.path.exists(backup):
        shutil.copy2(path, backup)
        print("backup  :", backup)

    data[at_old:at_old + len(OLD)] = NEW
    with open(path, "wb") as f:
        f.write(data)
    print("patched -> reports 13000")
    return 0


if __name__ == "__main__":
    sys.exit(main())
