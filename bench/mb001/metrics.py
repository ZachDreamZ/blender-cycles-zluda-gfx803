"""Score PNGs in a folder against the Cycles CPU reference."""
import json
import math
import os
import sys

import numpy as np
from PIL import Image
from scipy.ndimage import gaussian_filter

ROOT = r"C:\Users\Vendex\bracket-mb001"
REF = os.path.join(ROOT, "renders", "cycles_cpu.png")
LUMA = np.array([0.2126, 0.7152, 0.0722], dtype=np.float32)


def load(p):
    return np.asarray(Image.open(p).convert("RGB")).astype(np.float32) / 255.0


def ssim(a, b):
    x = a @ LUMA
    y = b @ LUMA
    c1, c2 = 0.01 ** 2, 0.03 ** 2
    mx = gaussian_filter(x, 1.5)
    my = gaussian_filter(y, 1.5)
    sxx = gaussian_filter(x * x, 1.5) - mx * mx
    syy = gaussian_filter(y * y, 1.5) - my * my
    sxy = gaussian_filter(x * y, 1.5) - mx * my
    return float(np.mean(((2 * mx * my + c1) * (2 * sxy + c2)) /
                         ((mx * mx + my * my + c1) * (sxx + syy + c2))))


ref = load(REF)
folder = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, "sweep", "renders")
out_json = sys.argv[2] if len(sys.argv) > 2 else os.path.join(ROOT, "sweep", "metrics.json")
ref_path = sys.argv[3] if len(sys.argv) > 3 else REF
if ref_path != REF:
    ref = load(ref_path)

rows = []
for name in sorted(os.listdir(folder)):
    if name.startswith("_") or name.endswith((".json", ".log", ".txt")):
        continue
    p = os.path.join(folder, name)
    if not os.path.isfile(p):
        continue
    try:
        img = load(p)
    except Exception:
        continue
    if img.shape != ref.shape:
        print("skip shape", name, img.shape, ref.shape)
        continue
    stem = name[:-4] if name.lower().endswith(".png") else name
    d = np.abs(img - ref)
    rmse = float(np.sqrt(np.mean(d ** 2)))
    psnr = float("inf") if rmse == 0 else 20.0 * math.log10(1.0 / rmse)
    row = {
        "name": stem,
        "rmse_255": rmse * 255.0,
        "psnr": psnr,
        "ssim": ssim(img, ref),
        "mae_255": float(np.mean(d) * 255.0),
        "pct_gt_2": float(np.mean(d.max(axis=2) > 2.0 / 255.0) * 100.0),
        "pct_gt_5": float(np.mean(d.max(axis=2) > 5.0 / 255.0) * 100.0),
        "max_255": float(d.max() * 255.0),
        "mean_lum_ratio": float((img @ LUMA).mean() / (ref @ LUMA).mean()),
    }
    rows.append(row)
    print("METRIC " + json.dumps(row))

with open(out_json, "w", encoding="utf-8") as fh:
    json.dump(rows, fh, indent=1)
print("METRICS_DONE", len(rows), out_json)
