"""TV2: Gom, chuẩn hóa nhãn (class 0, YOLO bbox 5 cột) và chia tập Train/Valid/Test cho biển số VN."""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import random
import shutil

import cv2
import numpy as np


@dataclass
class SampleItem:
    source: str
    sub_source: str
    img_path: Path
    lbl_path: Path
    boxes: list[tuple[int, float, float, float, float]]
    dhash: int
    md5: str
    plate_style: str  # "1-line" | "2-line" | "mixed"
    lighting: str     # "dark" | "normal" | "bright"
    width: int
    height: int


def compute_dhash(img_gray: np.ndarray, hash_size: int = 8) -> int:
    resized = cv2.resize(img_gray, (hash_size + 1, hash_size), interpolation=cv2.INTER_AREA)
    diff = resized[:, 1:] > resized[:, :-1]
    val = 0
    for b in diff.flatten():
        val = (val << 1) | int(b)
    return val


def parse_and_normalize_labels(lbl_path: Path) -> list[tuple[int, float, float, float, float]]:
    """Chuyển cả YOLO bbox (5 cột) và OBB/polygon (>=7 cột) về YOLO bbox 5 cột với class ID 0."""
    boxes: list[tuple[int, float, float, float, float]] = []
    if not lbl_path.exists():
        return boxes

    for raw_line in lbl_path.read_text(encoding="utf-8", errors="replace").splitlines():
        parts = raw_line.strip().split()
        if not parts:
            continue
        coords = [float(v) for v in parts[1:]]
        if len(parts) == 5:
            xc, yc, w, h = coords
            xmin = max(0.0, xc - w / 2.0)
            xmax = min(1.0, xc + w / 2.0)
            ymin = max(0.0, yc - h / 2.0)
            ymax = min(1.0, yc + h / 2.0)
        elif len(parts) >= 7 and len(coords) % 2 == 0:
            xs = coords[0::2]
            ys = coords[1::2]
            xmin = max(0.0, min(xs))
            xmax = min(1.0, max(xs))
            ymin = max(0.0, min(ys))
            ymax = min(1.0, max(ys))
        else:
            continue

        bw = xmax - xmin
        bh = ymax - ymin
        if bw <= 0.002 or bh <= 0.002:
            continue
        xc = (xmin + xmax) / 2.0
        yc = (ymin + ymax) / 2.0
        boxes.append((0, xc, yc, bw, bh))
    return boxes


def scan_sources(raw_root: Path) -> list[SampleItem]:
    candidates: list[tuple[str, str, Path, Path]] = []

    c_dir = raw_root / "cuongle4399"
    if c_dir.exists():
        for sp in ("train", "valid", "test"):
            img_dir = c_dir / sp / "images"
            lbl_dir = c_dir / sp / "labels"
            if not img_dir.exists():
                continue
            for img_path in sorted(img_dir.iterdir()):
                if img_path.suffix.lower() not in {".jpg", ".jpeg", ".png"}:
                    continue
                prefix = img_path.name.split("_")[0]
                candidates.append(("cuongle4399", prefix, img_path, lbl_dir / f"{img_path.stem}.txt"))

    t_dir = raw_root / "tunexus01"
    if t_dir.exists():
        img_dir = t_dir / "image"
        lbl_dir = t_dir / "label"
        for img_path in sorted(img_dir.iterdir()):
            if img_path.suffix.lower() not in {".jpg", ".jpeg", ".png"}:
                continue
            prefix = "CarLongPlate" if img_path.name.startswith("CarLong") else "xemay"
            candidates.append(("tunexus01", prefix, img_path, lbl_dir / f"{img_path.stem}.txt"))

    samples: list[SampleItem] = []
    for source, sub_source, img_path, lbl_path in candidates:
        boxes = parse_and_normalize_labels(lbl_path)
        if not boxes:
            continue
        raw_bytes = img_path.read_bytes()
        arr = np.frombuffer(raw_bytes, dtype=np.uint8)
        img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
        if img is None:
            continue
        h_img, w_img = img.shape[:2]
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        mean_luma = float(gray.mean())
        lighting = "dark" if mean_luma < 75.0 else ("bright" if mean_luma > 175.0 else "normal")

        styles = set()
        for _, _, _, bw, bh in boxes:
            aspect = (bw * w_img) / max(1e-6, bh * h_img)
            styles.add("1-line" if aspect >= 2.0 else "2-line")
        plate_style = next(iter(styles)) if len(styles) == 1 else "mixed"

        samples.append(
            SampleItem(
                source=source,
                sub_source=sub_source,
                img_path=img_path,
                lbl_path=lbl_path,
                boxes=boxes,
                dhash=compute_dhash(gray),
                md5=hashlib.md5(raw_bytes).hexdigest(),
                plate_style=plate_style,
                lighting=lighting,
                width=w_img,
                height=h_img,
            )
        )
    return samples


def deduplicate_samples(samples: list[SampleItem], max_hamming: int = 4) -> list[SampleItem]:
    """Loại ảnh trùng hoặc gần trùng (dHash Hamming <= max_hamming) để tránh data leakage."""
    hashes = np.array([s.dhash for s in samples], dtype=np.uint64)
    parent = list(range(len(samples)))
    pop16 = np.array([bin(i).count("1") for i in range(65536)], dtype=np.uint8)

    def find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a: int, b: int) -> None:
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[rb] = ra

    for i in range(len(samples)):
        xor = hashes[i + 1 :] ^ hashes[i]
        dist = (
            pop16[xor & 0xFFFF]
            + pop16[(xor >> 16) & 0xFFFF]
            + pop16[(xor >> 32) & 0xFFFF]
            + pop16[(xor >> 48) & 0xFFFF]
        )
        for m in np.where(dist <= max_hamming)[0]:
            union(i, i + 1 + int(m))

    clusters: dict[int, list[SampleItem]] = defaultdict(list)
    for idx, s in enumerate(samples):
        clusters[find(idx)].append(s)

    # Giữ 1 đại diện sạch nhất cho mỗi cụm (ưu tiên nhãn 5 cột gốc hoặc ảnh độ phân giải cao hơn)
    unique: list[SampleItem] = []
    for members in clusters.values():
        members.sort(key=lambda s: (s.width * s.height, len(s.boxes)), reverse=True)
        unique.append(members[0])
    return unique


def curate_balanced_subset(unique: list[SampleItem], target_total: int, seed: int) -> list[SampleItem]:
    """Chọn tập con cân bằng 1 dòng / 2 dòng, góc bãi xe / đường phố và ưu tiên ảnh tối/chói."""
    rng = random.Random(seed)
    quotas = {
        ("cuongle4399", "greenpack"): 650,
        ("cuongle4399", "carlong"): 500,
        ("cuongle4399", "Tgmt"): 500,
        ("cuongle4399", "Dieu"): 350,
        ("cuongle4399", "Hung"): 300,
        ("tunexus01", "CarLongPlate"): 350,
        ("tunexus01", "xemay"): 350,
    }
    by_group: dict[tuple[str, str], list[SampleItem]] = defaultdict(list)
    for s in unique:
        by_group[(s.source, s.sub_source)].append(s)

    selected: list[SampleItem] = []
    leftovers: list[SampleItem] = []

    for key, pool in sorted(by_group.items()):
        q = quotas.get(key, 0)
        # Ưu tiên giữ các ảnh điều kiện khó (dark / bright), phần còn lại lấy ngẫu nhiên có phân tầng plate_style
        hard = [s for s in pool if s.lighting in {"dark", "bright"}]
        normal = [s for s in pool if s.lighting == "normal"]
        rng.shuffle(hard)
        rng.shuffle(normal)
        ordered = hard + normal
        take = ordered[:q]
        selected.extend(take)
        leftovers.extend(ordered[q:])

    if len(selected) < target_total and leftovers:
        rng.shuffle(leftovers)
        selected.extend(leftovers[: target_total - len(selected)])
    elif len(selected) > target_total:
        rng.shuffle(selected)
        selected = selected[:target_total]

    return selected


def stratified_split(
    items: list[SampleItem],
    train_ratio: float = 0.75,
    valid_ratio: float = 0.15,
    seed: int = 42,
) -> dict[str, list[SampleItem]]:
    rng = random.Random(seed)
    strata: dict[tuple[str, str, str, str], list[SampleItem]] = defaultdict(list)
    for s in items:
        strata[(s.source, s.sub_source, s.plate_style, s.lighting)].append(s)

    splits: dict[str, list[SampleItem]] = {"train": [], "valid": [], "test": []}
    for _, group in sorted(strata.items()):
        rng.shuffle(group)
        n = len(group)
        if n == 1:
            splits["train"].append(group[0])
            continue
        if n == 2:
            splits["train"].append(group[0])
            splits["valid"].append(group[1])
            continue
        n_val = max(1, round(n * valid_ratio))
        n_test = max(1, round(n * (1.0 - train_ratio - valid_ratio)))
        while n_val + n_test >= n:
            if n_val >= n_test and n_val > 1:
                n_val -= 1
            elif n_test > 1:
                n_test -= 1
            else:
                break
        n_train = n - n_val - n_test
        splits["train"].extend(group[:n_train])
        splits["valid"].extend(group[n_train : n_train + n_val])
        splits["test"].extend(group[n_train + n_val :])

    return splits


def export_yolo_dataset(splits: dict[str, list[SampleItem]], out_dir: Path) -> dict:
    if out_dir.exists():
        shutil.rmtree(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    summary = {"splits": {}, "total_images": 0, "total_boxes": 0}
    seen_hashes: dict[str, set[int]] = {}

    for split_name, items in splits.items():
        img_out = out_dir / split_name / "images"
        lbl_out = out_dir / split_name / "labels"
        img_out.mkdir(parents=True, exist_ok=True)
        lbl_out.mkdir(parents=True, exist_ok=True)

        style_cnt = Counter()
        light_cnt = Counter()
        src_cnt = Counter()
        box_cnt = 0
        split_hashes = set()

        for idx, item in enumerate(items):
            stem = f"{item.source}_{item.sub_source}_{idx:05d}"
            ext = item.img_path.suffix.lower()
            if ext == ".jpeg":
                ext = ".jpg"
            dst_img = img_out / f"{stem}{ext}"
            dst_lbl = lbl_out / f"{stem}.txt"

            shutil.copy2(item.img_path, dst_img)
            lines = [
                f"0 {xc:.6f} {yc:.6f} {bw:.6f} {bh:.6f}"
                for _, xc, yc, bw, bh in item.boxes
            ]
            dst_lbl.write_text("\n".join(lines) + "\n", encoding="utf-8")

            box_cnt += len(lines)
            style_cnt[item.plate_style] += 1
            light_cnt[item.lighting] += 1
            src_cnt[f"{item.source}/{item.sub_source}"] += 1
            split_hashes.add(item.dhash)

        seen_hashes[split_name] = split_hashes
        summary["splits"][split_name] = {
            "images": len(items),
            "boxes": box_cnt,
            "plate_style": dict(style_cnt),
            "lighting": dict(light_cnt),
            "sources": dict(src_cnt),
        }
        summary["total_images"] += len(items)
        summary["total_boxes"] += box_cnt

    summary["leakage_dhash_overlap"] = {
        "train_valid": len(seen_hashes["train"] & seen_hashes["valid"]),
        "train_test": len(seen_hashes["train"] & seen_hashes["test"]),
        "valid_test": len(seen_hashes["valid"] & seen_hashes["test"]),
    }

    yaml_text = (
        f"path: {out_dir.resolve().as_posix()}\n"
        "train: train/images\n"
        "val: valid/images\n"
        "test: test/images\n\n"
        "nc: 1\n"
        "names:\n"
        "  0: license_plate\n"
    )
    (out_dir / "data.yaml").write_text(yaml_text, encoding="utf-8")
    (out_dir / "dataset_stats.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    return summary


def verify_exported_dataset(out_dir: Path) -> None:
    for sp in ("train", "valid", "test"):
        imgs = sorted((out_dir / sp / "images").iterdir())
        lbls = sorted((out_dir / sp / "labels").iterdir())
        assert len(imgs) == len(lbls) and len(imgs) > 0, f"Mismatch in {sp}: {len(imgs)} imgs vs {len(lbls)} lbls"
        img_stems = {p.stem for p in imgs}
        lbl_stems = {p.stem for p in lbls}
        assert img_stems == lbl_stems, f"Stem mismatch in {sp}"
        for lbl in lbls:
            lines = [ln.strip() for ln in lbl.read_text(encoding="utf-8").splitlines() if ln.strip()]
            assert lines, f"Empty label: {lbl}"
            for ln in lines:
                parts = ln.split()
                assert len(parts) == 5, f"Expected 5 columns in {lbl}: {ln}"
                assert parts[0] == "0", f"Expected class 0 in {lbl}: {ln}"
                xc, yc, bw, bh = map(float, parts[1:])
                assert 0.0 <= xc <= 1.0 and 0.0 <= yc <= 1.0, f"Out of range center in {lbl}: {ln}"
                assert 0.0 < bw <= 1.0 and 0.0 < bh <= 1.0, f"Invalid size in {lbl}: {ln}"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--raw-dir",
        type=Path,
        default=Path(r"C:\Users\buidu\.gemini\antigravity\brain\b7ff0778-2a11-40f2-94bd-a3e923264a8f\scratch\raw_sources"),
    )
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=Path(__file__).resolve().parent.parent / "datasets" / "vn_license_plate",
    )
    parser.add_argument("--target-total", type=int, default=3000)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()

    samples = scan_sources(args.raw_dir)
    print(f"Scanned valid labeled samples: {len(samples)}")
    unique = deduplicate_samples(samples, max_hamming=4)
    print(f"Unique visual clusters after dHash dedup: {len(unique)}")
    curated = curate_balanced_subset(unique, target_total=args.target_total, seed=args.seed)
    print(f"Curated subset size: {len(curated)}")
    splits = stratified_split(curated, train_ratio=0.75, valid_ratio=0.15, seed=args.seed)
    summary = export_yolo_dataset(splits, args.out_dir)
    verify_exported_dataset(args.out_dir)
    print("Dataset verification PASSED!")
    print(json.dumps(summary, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
