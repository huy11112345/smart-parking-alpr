"""Ghep thu: anh xe day du -> detector (TV2) -> recognize_plate (TV3) -> so voi labels.txt."""

from pathlib import Path

import cv2

from core.detector import detect_vehicle_and_plate
from core.ocr import recognize_plate
from core.postprocess import make_plate_key

FOLDER = Path("samples/tv2")
SAVE_DIR = Path("runs/pipeline")
SAVE_DIR.mkdir(parents=True, exist_ok=True)

labels = {}
for line in (FOLDER / "labels.txt").read_text(encoding="utf-8").splitlines():
    if "," in line:
        name, truth = line.split(",", 1)
        labels[name.strip()] = truth.strip()

rows = []
ok = wrong = miss = 0

for stt, (name, truth) in enumerate(labels.items(), start=1):
    img = cv2.imread(str(FOLDER / name))
    if img is None:
        rows.append((stt, name, "-", truth, "-", "-", "-", "MISS"))
        miss += 1
        continue

    det = detect_vehicle_and_plate(img)
    vtype = det.get("vehicle_type", "-") if det else "-"
    crop = det.get("plate_crop") if det else None

    if crop is None:
        rows.append((stt, name, vtype, truth, "-", "-", "-", "MISS"))
        miss += 1
        continue

    cv2.imwrite(str(SAVE_DIR / f"crop_{name}"), crop)
    res = recognize_plate(crop)
    match = make_plate_key(res["plate_number"]) == make_plate_key(truth)
    ok += match
    wrong += not match
    rows.append((
        stt, name, vtype, truth,
        res["plate_number"], res["raw_text"],
        f"{res['ocr_conf']:.2f}", "ĐÚNG" if match else "SAI",
    ))

headers = ("STT", "Ảnh", "Loại xe", "Biển thật", "OCR đọc", "raw", "Conf", "KQ")
widths = [4, 18, 10, 14, 14, 14, 6, 6]

def fmt(vals):
    cells = []
    for i, (v, w) in enumerate(zip(vals, widths)):
        cells.append(str(v).rjust(w) if i == 0 else str(v).ljust(w))
    return "  ".join(cells)

sep = "  ".join("-" * w for w in widths)
print()
print(fmt(headers))
print(sep)
for r in rows:
    print(fmt(r))
print(sep)

total = len(labels)
pct = (ok / total * 100) if total else 0
print(f"TONG KET: dung {ok}/{total} ({pct:.0f}%) | detector bo sot: {miss} | OCR sai: {wrong}")