"""Chạy recognize_plate() trên samples/tv3 và so với labels.txt."""

import time
from pathlib import Path

import cv2

from core.ocr import recognize_plate
from core.postprocess import make_plate_key

FOLDER = Path("samples/tv3")

labels = {}
for line in (FOLDER / "labels.txt").read_text(encoding="utf-8").splitlines():
    if "," in line:
        name, truth = line.split(",", 1)
        labels[name.strip()] = truth.strip()

ok = 0
for name, truth in labels.items():
    img = cv2.imread(str(FOLDER / name))
    if img is None:
        print(f"[KHÔNG ĐỌC ĐƯỢC] {name}")
        continue
    t0 = time.time()
    res = recognize_plate(img)
    ms = (time.time() - t0) * 1000
    match = make_plate_key(res["plate_number"]) == make_plate_key(truth)
    ok += match
    print(f"{'ĐÚNG' if match else 'SAI '} {name:20} thật={truth:12} "
          f"OCR={res['plate_number']!r:14} raw={res['raw_text']!r} "
          f"conf={res['ocr_conf']} {ms:.0f}ms")

print(f"\nExact match: {ok}/{len(labels)}")