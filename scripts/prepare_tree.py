"""Copy Blender's shipped Cycles sources into `src_tree/`, which the build compiles from.

The build needs the full header tree on the include path, and Blender ships it under
`<version>/scripts/addons_core/cycles/source`. Rather than redistributing 2 MB of GPL headers,
this copies them out of your install.

Nothing is modified: the tree is byte-identical to what Blender ships, and `EVIDENCE.md`
records the measurements that show the unmodified sources are correct on this backend.

Usage:
    python prepare_tree.py [--force]
"""

import argparse
import os
import shutil
import sys

import zl_paths


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--force", action="store_true", help="re-copy even if src_tree exists")
    args = ap.parse_args()

    src = zl_paths.cycles_source()
    dst = zl_paths.SRC_TREE

    if os.path.isdir(dst) and not args.force:
        print("src_tree already exists:", dst)
        print("(pass --force to refresh it)")
        return 0

    if os.path.isdir(dst):
        shutil.rmtree(dst)
    print("copying", src, "->", dst)
    shutil.copytree(src, dst)

    n = sum(len(files) for _root, _dirs, files in os.walk(dst))
    print("ready:", dst, "(%d files)" % n)
    return 0


if __name__ == "__main__":
    sys.exit(main())
