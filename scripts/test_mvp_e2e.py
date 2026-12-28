"""TV1: Kiểm thử tích hợp MVP End-to-End (Tuần 3 – Mốc M3).

Kiểm tra ghép thật giữa:
- core/controller.py (TV1)
- core/detector.py + models/*.pt (TV2)
- core/postprocess.py + core/ocr.py (TV3)
- database/db.py trên SQLite thật (TV4)
- Kiểm tra cú pháp & khởi động an toàn app.py (TV5)
"""

from datetime import date, timedelta
from pathlib import Path
import py_compile
import tempfile
from unittest.mock import patch

import numpy as np

import config
from core import controller
from core.detector import detect_vehicle_and_plate
from core.postprocess import make_plate_key, normalize_vn_plate
from database import db


def _dummy_img() -> np.ndarray:
    return np.full((240, 360, 3), 220, dtype=np.uint8)


def test_mvp_end_to_end() -> None:
    # 1. Kiểm tra cú pháp tất cả các file cốt lõi kể cả app.py
    root = Path(__file__).resolve().parent.parent
    for rel in [
        "app.py",
        "config.py",
        "core/controller.py",
        "core/detector.py",
        "core/preprocess.py",
        "core/ocr.py",
        "core/postprocess.py",
        "database/db.py",
    ]:
        py_compile.compile(str(root / rel), doraise=True)

    # 2. Kiểm tra quy tắc MĐ -> MD trong make_plate_key
    assert make_plate_key("29-MĐ1 001.60") == "29MD100160"
    norm_plate, ok_vn = normalize_vn_plate("59-VI 793.79")
    assert norm_plate == "59V1-793.79" and ok_vn is True

    # 3. Kiểm tra nạp thật 2 trọng số YOLO offline của TV2 trên ảnh trống (không crash)
    blank = _dummy_img()
    det_res = detect_vehicle_and_plate(blank)
    assert set(det_res.keys()) == {
        "vehicle_type",
        "vehicle_conf",
        "plate_crop",
        "plate_bbox",
        "plate_conf",
        "annotated_image",
    }

    # 4. Kiểm tra tích hợp thật controller.py <-> database/db.py (SQLite thật trên thư mục tạm)
    with tempfile.TemporaryDirectory() as tmp_dir:
        tmp_path = Path(tmp_dir)
        test_db = tmp_path / "mvp_test.db"
        captures_dir = tmp_path / "captures"

        with patch.object(db, "DB_PATH", test_db), patch.object(config, "CAPTURES_DIR", captures_dir):
            db.init_db(test_db)

            # Thêm, sửa (bằng alias 'plate' & 'plate_number'), gia hạn vé tháng
            today = date.today()
            tid = db.add_monthly_ticket(
                "29-MĐ1 001.60",
                "motorbike",
                "Nguyễn Văn A",
                today.isoformat(),
                (today + timedelta(days=30)).isoformat(),
            )
            db.update_monthly_ticket(tid, plate="29-MĐ1 001.60", owner="Nguyễn Văn A (Đã sửa)")
            renewed = db.renew_monthly_ticket(tid, 1)
            assert renewed["plate_key"] == "29MD100160"

            # Luồng 4a: Xe máy điện vé tháng (MĐ) vào tự động -> lưu SQLite thật -> ra tự động phí 0đ
            det_bike = {
                "vehicle_type": "motorbike",
                "vehicle_conf": 0.96,
                "plate_crop": blank,
                "plate_bbox": (10, 10, 120, 90),
                "plate_conf": 0.95,
                "annotated_image": blank,
            }
            ocr_md = {
                "raw_text": "29MD100160",
                "plate_number": "29MD1-001.60",
                "plate_key": "29MD100160",
                "ocr_conf": 0.99,
                "is_valid_format": True,
                "line_type": "2-line",
                "processed_crop": blank,
            }
            with patch.object(controller.detector_mod, "detect_vehicle_and_plate", return_value=det_bike), \
                 patch.object(controller.ocr_mod, "recognize_plate", return_value=ocr_md):
                r_in = controller.process_entry(blank)
                assert r_in["decision"] == "AUTO_OPEN", r_in
                assert r_in["is_monthly"] is True
                assert Path(r_in["entry_image_path"]).exists()

                # Vào trùng -> DENY
                r_dup = controller.process_entry(blank)
                assert r_dup["decision"] == "DENY", r_dup

                # Ra tự động -> khớp vé tháng, phí 0đ
                r_out = controller.process_exit(blank)
                assert r_out["decision"] == "AUTO_OPEN", r_out
                assert r_out["fee"] == 0
                assert r_out["exact_match"] is True

            # Luồng 4b: Ô tô vé lượt vào tự động -> ra bị đọc lệch 1 ký tự -> MANUAL_CONFIRM + candidates -> xác nhận thủ công
            det_car = {**det_bike, "vehicle_type": "car"}
            ocr_car_in = {
                "raw_text": "51G89583",
                "plate_number": "51G-895.83",
                "plate_key": "51G89583",
                "ocr_conf": 0.98,
                "is_valid_format": True,
                "line_type": "1-line",
                "processed_crop": blank,
            }
            ocr_car_typo = {
                "raw_text": "61G89583",
                "plate_number": "61G-895.83",
                "plate_key": "61G89583",
                "ocr_conf": 0.90,
                "is_valid_format": True,
                "line_type": "1-line",
                "processed_crop": blank,
            }
            with patch.object(controller.detector_mod, "detect_vehicle_and_plate", return_value=det_car), \
                 patch.object(controller.ocr_mod, "recognize_plate", return_value=ocr_car_in):
                c_in = controller.process_entry(blank)
                assert c_in["decision"] == "AUTO_OPEN", c_in
                car_sid = c_in["session_id"]

            with patch.object(controller.detector_mod, "detect_vehicle_and_plate", return_value=det_car), \
                 patch.object(controller.ocr_mod, "recognize_plate", return_value=ocr_car_typo):
                c_out_fuzzy = controller.process_exit(blank)
                assert c_out_fuzzy["decision"] == "MANUAL_CONFIRM", c_out_fuzzy
                assert c_out_fuzzy["exact_match"] is False
                assert len(c_out_fuzzy["candidates"]) == 1
                assert c_out_fuzzy["candidates"][0]["id"] == car_sid

            c_manual = controller.confirm_manual_exit(car_sid, "51G-895.83", blank, note="Bao ve doi chieu khop")
            assert c_manual["status"] == "OPENED_MANUAL"
            assert c_manual["fee"] == 20000

            # Luồng 4c: Loại xe 'unknown' -> KHÔNG crash DB, tự chuyển MANUAL_CONFIRM
            det_unk = {**det_bike, "vehicle_type": "unknown"}
            with patch.object(controller.detector_mod, "detect_vehicle_and_plate", return_value=det_unk), \
                 patch.object(controller.ocr_mod, "recognize_plate", return_value=ocr_car_in):
                u_in = controller.process_entry(blank)
                assert u_in["decision"] == "MANUAL_CONFIRM", u_in

            # Kiểm tra thống kê, bộ lọc lịch sử AUTO/MANUAL, logs & CSV UTF-8 BOM
            stats = db.get_dashboard_stats()
            assert stats["today_revenue"] == 20000
            assert 0.0 <= stats["auto_rate"] <= 100.0
            auto_hist = db.query_history(mode="AUTO")
            manual_hist = db.query_history(mode="MANUAL")
            assert len(auto_hist) == 1 and len(manual_hist) == 1
            csv_bytes = db.export_history_csv()
            assert csv_bytes.startswith(b"\xef\xbb\xbf")
            logs = db.get_logs(limit=50)
            assert len(logs) >= 5

            print("PASS MVP END-TO-END INTEGRATION TEST!")
            print(f"Stats: {stats} | Auto hist: {len(auto_hist)} | Manual hist: {len(manual_hist)} | Logs: {len(logs)}")


if __name__ == "__main__":
    test_mvp_end_to_end()
