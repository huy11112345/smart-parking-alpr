"""TV2: Kiểm thử cục bộ core/detector.py với 4 kịch bản & đo thời gian suy luận trên CPU."""

from __future__ import annotations

import argparse
from pathlib import Path
import sys
import time
from unittest.mock import patch

import cv2
import numpy as np

# Đảm bảo import được config và core khi chạy trực tiếp `python scripts/test_detector.py`
ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from config import COCO_MODEL_PATH, PLATE_MODEL_PATH
import core.detector as det_mod
from core.detector import _get_models, detect_vehicle_and_plate, select_best_frame

DEFAULT_TEST_DIR = ROOT_DIR / "datasets" / "vn_license_plate" / "test"
DEFAULT_OUT_DIR = ROOT_DIR / "runs" / "detector_test"


def _read_image_unicode(path: Path) -> np.ndarray:
    data = np.frombuffer(path.read_bytes(), dtype=np.uint8)
    img = cv2.imdecode(data, cv2.IMREAD_COLOR)
    if img is None:
        raise ValueError(f"Không đọc được ảnh: {path}")
    return img


def _save_image_unicode(path: Path, image_bgr: np.ndarray) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    ok, buf = cv2.imencode(".jpg", image_bgr)
    if not ok:
        raise RuntimeError(f"Không mã hóa được ảnh xuất: {path}")
    path.write_bytes(buf.tobytes())


def _pick_sample_by_aspect(test_dir: Path, keyword: str, min_aspect: float = 0.0, max_aspect: float = 99.0) -> Path | None:
    img_dir = test_dir / "images"
    lbl_dir = test_dir / "labels"
    if not img_dir.exists() or not lbl_dir.exists():
        return None

    for img_p in sorted(img_dir.iterdir()):
        if keyword.lower() not in img_p.name.lower():
            continue
        lbl_p = lbl_dir / f"{img_p.stem}.txt"
        if not lbl_p.exists():
            continue
        lines = [ln.strip().split() for ln in lbl_p.read_text(encoding="utf-8").splitlines() if ln.strip()]
        if len(lines) != 1 or len(lines[0]) != 5:
            continue
        _, _, _, bw, bh = map(float, lines[0])
        img = _read_image_unicode(img_p)
        h, w = img.shape[:2]
        aspect = (bw * w) / max(1e-6, bh * h)
        if min_aspect <= aspect <= max_aspect:
            return img_p
    return None


def _sample_video_frames(video_path: Path, target_fps: float = 4.0, max_frames: int = 24) -> list[np.ndarray]:
    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        raise RuntimeError(f"Không mở được file video: {video_path}")
    src_fps = cap.get(cv2.CAP_PROP_FPS) or 25.0
    step = max(1, int(round(src_fps / max(0.5, target_fps))))

    frames: list[np.ndarray] = []
    idx = 0
    try:
        while len(frames) < max_frames:
            ok, frame = cap.read()
            if not ok:
                break
            if idx % step == 0:
                frames.append(frame)
            idx += 1
    finally:
        cap.release()
    return frames


def _build_synthetic_video_frames(sharp_img: np.ndarray) -> list[np.ndarray]:
    """Tạo chuỗi 5 khung hình mô phỏng xe tiến lại gần rồi rời xa (dùng khi chưa có file .mp4 thật)."""
    h, w = sharp_img.shape[:2]
    far_small = cv2.resize(sharp_img, (max(64, int(w * 0.45)), max(64, int(h * 0.45))), interpolation=cv2.INTER_AREA)
    far_canvas = np.full_like(sharp_img, 40)
    oy = (h - far_small.shape[0]) // 2
    ox = (w - far_small.shape[1]) // 2
    far_canvas[oy : oy + far_small.shape[0], ox : ox + far_small.shape[1]] = far_small

    blur_heavy = cv2.GaussianBlur(sharp_img, (25, 25), 0)
    blur_light = cv2.GaussianBlur(sharp_img, (9, 9), 0)
    return [far_canvas, blur_heavy, sharp_img, blur_light, far_canvas]


def _run_scenario(name: str, image_bgr: np.ndarray, out_dir: Path) -> tuple[dict, float]:
    t0 = time.perf_counter()
    res = detect_vehicle_and_plate(image_bgr)
    elapsed_ms = (time.perf_counter() - t0) * 1000.0

    if res["annotated_image"] is not None:
        _save_image_unicode(out_dir / f"{name}_annotated.jpg", res["annotated_image"])
    if res["plate_crop"] is not None:
        _save_image_unicode(out_dir / f"{name}_crop.jpg", res["plate_crop"])
    return res, elapsed_ms


def run_unit_tests() -> None:
    """Chạy unit tests (mock YOLO) cho toàn bộ logic detector, gồm phân loại xe 3 bậc."""

    class _FakeTensor:
        def __init__(self, arr):
            self._arr = np.asarray(arr, dtype=float)

        def cpu(self):
            return self

        def numpy(self):
            return self._arr

    class _FakeBoxes:
        def __init__(self, rows):
            self._rows = rows
            if rows:
                arr = np.asarray(rows, dtype=float)
                self.xyxy = _FakeTensor(arr[:, :4])
                self.conf = _FakeTensor(arr[:, 4])
                self.cls = _FakeTensor(arr[:, 5])
            else:
                self.xyxy = _FakeTensor(np.zeros((0, 4)))
                self.conf = _FakeTensor(np.zeros((0,)))
                self.cls = _FakeTensor(np.zeros((0,)))

        def __len__(self):
            return len(self._rows)

    class _FakeResult:
        def __init__(self, rows, names):
            self.boxes = _FakeBoxes(rows)
            self.names = names

    class _FakeModel:
        def __init__(self, fn):
            self.fn = fn
            self.calls = 0
            self.last_kwargs = {}

        def __call__(self, img, **kwargs):
            self.calls += 1
            self.last_kwargs = dict(kwargs)
            return [self.fn(img, **kwargs)]

    coco_names = {0: "person", 2: "car", 3: "motorcycle", 5: "bus", 7: "truck"}
    plate_names = {0: "license_plate"}
    img = np.full((480, 640, 3), 120, dtype=np.uint8)
    img_orig = img.copy()

    orig_coco = det_mod._COCO_MODEL
    orig_plate = det_mod._PLATE_MODEL
    try:
        # 1. Ảnh lỗi/rỗng
        for bad in (None, np.array([]), np.zeros((10,), dtype=np.uint8)):
            r = det_mod.detect_vehicle_and_plate(bad)
            assert r["vehicle_type"] == "unknown" and r["plate_crop"] is None and r["plate_conf"] == 0.0

        # 2. Singleton cache nạp 1 lần
        load_calls = 0

        def _fake_loader(path, desc):
            nonlocal load_calls
            load_calls += 1
            return _FakeModel(lambda im, **kw: _FakeResult([], {}))

        det_mod._COCO_MODEL = None
        det_mod._PLATE_MODEL = None
        with patch.object(det_mod, "_load_yolo_model", side_effect=_fake_loader):
            a = det_mod._get_models()
            b = det_mod._get_models()
            assert a[0] is b[0] and a[1] is b[1] and load_calls == 2

        # 3. Bậc 1: ưu tiên xe conf >= 0.25 chứa biển số, padding 8%, không mutate ảnh gốc
        coco_m = _FakeModel(lambda im, **kw: _FakeResult([
            (10, 50, 300, 420, 0.95, 5),     # bus xa biển số
            (380, 140, 560, 410, 0.88, 3),   # motorbike chứa biển số
        ], coco_names))
        plate_m = _FakeModel(lambda im, **kw: _FakeResult([
            (440, 300, 520, 360, 0.91, 0),
        ], plate_names))
        det_mod._COCO_MODEL = coco_m
        det_mod._PLATE_MODEL = plate_m
        res1 = det_mod.detect_vehicle_and_plate(img)
        assert coco_m.calls == 1 and abs(coco_m.last_kwargs.get("conf", -1) - det_mod.VEHICLE_FALLBACK_CONF_THRESHOLD) < 1e-9
        assert np.array_equal(img, img_orig)
        assert res1["vehicle_type"] == "motorbike" and abs(res1["vehicle_conf"] - 0.88) < 1e-6
        assert res1["plate_crop"].shape == (70, 92, 3)

        # 4. Bậc 2 (chấp nhận): COCO 0.10 <= conf < 0.25 chứa tâm biển số
        coco_t2_hit = _FakeModel(lambda im, **kw: _FakeResult([
            (150, 80, 480, 400, 0.22, 2),    # car ngưỡng thấp chứa tâm biển số
        ], coco_names))
        plate_t2 = _FakeModel(lambda im, **kw: _FakeResult([
            (230, 250, 318, 275, 0.85, 0),
        ], plate_names))
        det_mod._COCO_MODEL = coco_t2_hit
        det_mod._PLATE_MODEL = plate_t2
        res_t2_hit = det_mod.detect_vehicle_and_plate(img)
        assert coco_t2_hit.calls == 1
        assert res_t2_hit["vehicle_type"] == "car" and abs(res_t2_hit["vehicle_conf"] - 0.22) < 1e-6

        # 5. Bậc 2 (từ chối xe ở xa) -> rơi xuống Bậc 3 với biển 2 dòng (giữ unknown)
        coco_t2_far = _FakeModel(lambda im, **kw: _FakeResult([
            (0, 0, 90, 90, 0.18, 2),         # car ngưỡng thấp nhưng rất xa biển số
        ], coco_names))
        plate_2line = _FakeModel(lambda im, **kw: _FakeResult([
            (300, 280, 380, 350, 0.90, 0),   # aspect = 80/70 = 1.14 < 2.2
        ], plate_names))
        det_mod._COCO_MODEL = coco_t2_far
        det_mod._PLATE_MODEL = plate_2line
        res_t2_far = det_mod.detect_vehicle_and_plate(img)
        assert coco_t2_far.calls == 1
        assert res_t2_far["vehicle_type"] == "unknown" and res_t2_far["vehicle_conf"] == 0.0

        # 6. Bậc 3 (fallback hình học biển VN): không có xe hợp lệ + biển dài 1 dòng aspect >= 2.2 -> car (0.35)
        coco_empty = _FakeModel(lambda im, **kw: _FakeResult([
            (0, 0, 60, 60, 0.14, 3),         # motorbike ngưỡng thấp ở xa -> bị loại ở Bậc 2
        ], coco_names))
        plate_1line = _FakeModel(lambda im, **kw: _FakeResult([
            (200, 300, 332, 340, 0.91, 0),   # aspect = 132/40 = 3.30 >= 2.2
        ], plate_names))
        det_mod._COCO_MODEL = coco_empty
        det_mod._PLATE_MODEL = plate_1line
        res_t3 = det_mod.detect_vehicle_and_plate(img)
        assert res_t3["vehicle_type"] == "car" and abs(res_t3["vehicle_conf"] - 0.35) < 1e-6

        # 7. Edge bbox clamping & không có biển số
        det_mod._COCO_MODEL = _FakeModel(lambda im, **kw: _FakeResult([(0, 0, 200, 200, 0.77, 7)], coco_names))
        det_mod._PLATE_MODEL = _FakeModel(lambda im, **kw: _FakeResult([(0, 0, 50, 20, 0.85, 0)], plate_names))
        r_edge = det_mod.detect_vehicle_and_plate(img)
        assert r_edge["vehicle_type"] == "car" and r_edge["plate_crop"].shape == (22, 54, 3)

        det_mod._PLATE_MODEL = _FakeModel(lambda im, **kw: _FakeResult([], plate_names))
        det_mod._COCO_MODEL = _FakeModel(lambda im, **kw: _FakeResult([], coco_names))
        r_none = det_mod.detect_vehicle_and_plate(img)
        assert r_none["vehicle_type"] == "unknown" and r_none["plate_crop"] is None and r_none["plate_conf"] == 0.0

        # 8. select_best_frame: rỗng, nét/lớn vs mờ/nhỏ, fallback không biển số
        bf, br = det_mod.select_best_frame([])
        assert bf is None and br["plate_crop"] is None

        f_blur = np.full((480, 640, 3), 100, dtype=np.uint8)
        f_tiny = np.full((480, 640, 3), 100, dtype=np.uint8)
        f_crisp = np.full((480, 640, 3), 100, dtype=np.uint8)
        for y in range(250, 370, 4):
            for x in range(200, 440, 4):
                if ((x // 4) + (y // 4)) % 2 == 0:
                    f_crisp[y : y + 4, x : x + 4] = 255
        f_blur[250:370, 200:440] = cv2.GaussianBlur(f_crisp[250:370, 200:440], (31, 31), 0)
        for y in range(200, 230, 4):
            for x in range(200, 260, 4):
                if ((x // 4) + (y // 4)) % 2 == 0:
                    f_tiny[y : y + 4, x : x + 4] = 255
        pmap = {
            id(f_blur): [(200, 250, 440, 370, 0.90, 0)],
            id(f_tiny): [(200, 200, 260, 230, 0.91, 0)],
            id(f_crisp): [(200, 250, 440, 370, 0.90, 0)],
        }
        det_mod._PLATE_MODEL = _FakeModel(lambda im, **kw: _FakeResult(pmap[id(im)], plate_names))
        det_mod._COCO_MODEL = _FakeModel(lambda im, **kw: _FakeResult([(100, 100, 500, 450, 0.9, 2)], coco_names))
        best_f, _ = det_mod.select_best_frame([f_blur, f_tiny, f_crisp])
        assert best_f is f_crisp

        f0, f1, f2 = np.zeros((100, 100, 3), np.uint8), np.ones((100, 100, 3), np.uint8), np.full((100, 100, 3), 2, np.uint8)
        vmap = {id(f0): [(10, 10, 50, 50, 0.4, 2)], id(f1): [(10, 10, 50, 50, 0.85, 2)], id(f2): []}
        plate_fb = _FakeModel(lambda im, **kw: _FakeResult([], plate_names))
        coco_fb = _FakeModel(lambda im, **kw: _FakeResult(vmap[id(im)], coco_names))
        det_mod._PLATE_MODEL = plate_fb
        det_mod._COCO_MODEL = coco_fb
        best_f2, best_r2 = det_mod.select_best_frame([f0, f1, f2])
        assert best_f2 is f1 and best_r2["plate_crop"] is None and abs(best_r2["vehicle_conf"] - 0.85) < 1e-6
        assert plate_fb.calls == 3 and coco_fb.calls == 3

        # 9. Tối ưu 2 pha: 5 frame có biển số -> plate_model gọi 5 lần, coco_model chỉ gọi đúng 1 lần
        f_seq = [f_blur.copy(), f_tiny.copy(), f_blur.copy(), f_crisp.copy(), f_tiny.copy()]
        seq_pmap = {
            id(f_seq[0]): [(200, 250, 440, 370, 0.88, 0)],
            id(f_seq[1]): [(200, 200, 260, 230, 0.90, 0)],
            id(f_seq[2]): [(200, 250, 440, 370, 0.89, 0)],
            id(f_seq[3]): [(200, 250, 440, 370, 0.91, 0)],
            id(f_seq[4]): [(200, 200, 260, 230, 0.87, 0)],
        }
        plate_2p = _FakeModel(lambda im, **kw: _FakeResult(seq_pmap[id(im)], plate_names))
        coco_2p = _FakeModel(lambda im, **kw: _FakeResult([(100, 100, 500, 450, 0.92, 2)], coco_names))
        det_mod._PLATE_MODEL = plate_2p
        det_mod._COCO_MODEL = coco_2p
        best_2p, res_2p = det_mod.select_best_frame(f_seq)
        assert best_2p is f_seq[3]
        assert plate_2p.calls == 5, f"Kỳ vọng plate_model gọi 5 lần, thực tế {plate_2p.calls}"
        assert coco_2p.calls == 1, f"Kỳ vọng coco_model gọi đúng 1 lần, thực tế {coco_2p.calls}"
        assert abs(coco_2p.last_kwargs.get("conf", -1) - det_mod.VEHICLE_FALLBACK_CONF_THRESHOLD) < 1e-9
        assert res_2p["vehicle_type"] == "car" and res_2p["annotated_image"] is not None
        assert res_2p["plate_crop"] is not None
    finally:
        det_mod._COCO_MODEL = orig_coco
        det_mod._PLATE_MODEL = orig_plate

    print("✅ Unit tests (9/9 nhóm: invalid, singleton, Bậc 1, Bậc 2 hit/reject, Bậc 3 car/unknown, edge, video, 2-phase): PASS!")


def main() -> int:
    parser = argparse.ArgumentParser(description="Kiểm thử 4 kịch bản & đo hiệu năng CPU cho core/detector.py")
    parser.add_argument("--unit-only", action="store_true", help="Chỉ chạy unit tests (mock YOLO)")
    parser.add_argument("--run-unit-tests", action="store_true", help="Chạy unit tests trước khi test suy luận thật")
    parser.add_argument("--car", type=Path, default=None, help="Đường dẫn ảnh ô tô biển 1 dòng")
    parser.add_argument("--motorbike", type=Path, default=None, help="Đường dẫn ảnh xe máy biển 2 dòng")
    parser.add_argument("--no-plate", type=Path, default=None, help="Đường dẫn ảnh không có biển số / mờ")
    parser.add_argument("--video", type=Path, default=None, help="Đường dẫn video xe chạy qua (.mp4/.avi)")
    parser.add_argument("--fps", type=float, default=4.0, help="Tần suất lấy mẫu khung hình video (3-5 fps)")
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_OUT_DIR, help="Thư mục lưu ảnh kết quả kiểm thử")
    args = parser.parse_args()

    if args.unit_only:
        run_unit_tests()
        return 0
    if args.run_unit_tests:
        run_unit_tests()

    # Kiểm tra trọng số cục bộ trước khi chạy (phục vụ offline 100%)
    missing = [p for p in (COCO_MODEL_PATH, PLATE_MODEL_PATH) if not p.exists()]
    if missing:
        print("❌ Thiếu file trọng số YOLO để chạy kiểm thử thực tế trên CPU:")
        for p in missing:
            print(f"   - {p}")
        print("\nHướng dẫn:")
        print(f"   1. Đặt trọng số COCO vào: {COCO_MODEL_PATH}")
        print(f"   2. Đặt best_plate.pt (train từ Colab Bước 3) vào: {PLATE_MODEL_PATH}")
        print("   3. Chạy lại: .\\.venv\\Scripts\\python.exe scripts\\test_detector.py")
        return 2

    car_path = args.car or _pick_sample_by_aspect(DEFAULT_TEST_DIR, "carlong", min_aspect=2.5)
    moto_path = args.motorbike or _pick_sample_by_aspect(DEFAULT_TEST_DIR, "xemay", max_aspect=1.8)
    if car_path is None or moto_path is None:
        print("❌ Không tìm thấy ảnh mẫu ô tô 1 dòng / xe máy 2 dòng. Hãy truyền --car và --motorbike.")
        return 2

    car_img = _read_image_unicode(car_path)
    moto_img = _read_image_unicode(moto_path)
    blur_img = cv2.GaussianBlur(car_img, (41, 41), 0)
    no_plate_img = _read_image_unicode(args.no_plate) if args.no_plate else np.full((480, 640, 3), 180, dtype=np.uint8)

    if args.video:
        frames = _sample_video_frames(args.video, target_fps=args.fps)
        video_source_label = f"{args.video.name} ({len(frames)} frames @ {args.fps:.1f} fps)"
    else:
        frames = _build_synthetic_video_frames(car_img)
        video_source_label = f"synthetic_sequence ({len(frames)} frames mô phỏng từ {car_path.name})"

    # Đo thời gian nạp model Singleton lần đầu
    t_load = time.perf_counter()
    _get_models()
    load_ms = (time.perf_counter() - t_load) * 1000.0

    # Chạy 1 lượt warm-up nhẹ để số đo CPU phản ánh ổn định
    _ = detect_vehicle_and_plate(car_img)

    print(f"⏱️  Thời gian nạp model (Singleton, chỉ 1 lần đầu): {load_ms:.1f} ms")
    print(f"📁 Ảnh ô tô 1 dòng  : {car_path}")
    print(f"📁 Ảnh xe máy 2 dòng: {moto_path}")
    print(f"🎬 Nguồn video      : {video_source_label}\n")

    scenarios = [
        ("1_car_1line", car_img),
        ("2_motorbike_2line", moto_img),
        ("3a_blurred_plate", blur_img),
        ("3b_no_plate", no_plate_img),
    ]

    rows: list[tuple[str, dict, float]] = []
    for name, img in scenarios:
        res, ms = _run_scenario(name, img, args.out_dir)
        rows.append((name, res, ms))

    # Kịch bản 4: chọn khung hình tốt nhất từ chuỗi frame video
    t_vid = time.perf_counter()
    best_frame, best_res = select_best_frame(frames)
    vid_total_ms = (time.perf_counter() - t_vid) * 1000.0
    if best_frame is not None and best_res["annotated_image"] is not None:
        _save_image_unicode(args.out_dir / "4_video_best_annotated.jpg", best_res["annotated_image"])
    if best_res["plate_crop"] is not None:
        _save_image_unicode(args.out_dir / "4_video_best_crop.jpg", best_res["plate_crop"])

    print("=" * 98)
    print(f"{'Kịch bản':<20} {'Loại xe':<11} {'V.Conf':>7} {'P.Conf':>7} {'Crop':>14} {'Latency(ms)':>12} {'BBox'}")
    print("-" * 98)
    for name, res, ms in rows:
        crop_shape = str(res["plate_crop"].shape[:2][::-1]) if res["plate_crop"] is not None else "None"
        print(
            f"{name:<20} {res['vehicle_type']:<11} {res['vehicle_conf']:>7.3f} "
            f"{res['plate_conf']:>7.3f} {crop_shape:>14} {ms:>12.1f} {res['plate_bbox']}"
        )
    best_crop_shape = str(best_res["plate_crop"].shape[:2][::-1]) if best_res["plate_crop"] is not None else "None"
    print(
        f"{'4_video_best':<20} {best_res['vehicle_type']:<11} {best_res['vehicle_conf']:>7.3f} "
        f"{best_res['plate_conf']:>7.3f} {best_crop_shape:>14} {vid_total_ms:>12.1f} {best_res['plate_bbox']}"
    )
    print("=" * 98)

    avg_img_ms = sum(ms for _, _, ms in rows) / len(rows)
    per_frame_vid_ms = vid_total_ms / max(1, len(frames))
    print(f"\n📊 Trung bình suy luận ảnh đơn trên CPU : {avg_img_ms:.1f} ms/ảnh")
    print(f"📊 Trung bình xử lý video trên CPU      : {per_frame_vid_ms:.1f} ms/frame (tổng {vid_total_ms:.1f} ms / {len(frames)} frames)")
    print(f"🖼️  Ảnh kết quả đã lưu tại              : {args.out_dir}")

    # Kiểm tra an toàn kịch bản không biển số
    no_plate_res = rows[-1][1]
    if no_plate_res["plate_crop"] is None:
        print("✅ Kịch bản không có biển số trả plate_crop=None (chuyển MANUAL_CONFIRM đúng hợp đồng).")
    else:
        print("⚠️ Kịch bản 3b_no_plate phát hiện nhầm vùng biển số — hãy kiểm tra lại ngưỡng PLATE_CONF_THRESHOLD.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
