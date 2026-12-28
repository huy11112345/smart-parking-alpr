"""TV1: Bộ unit test cho core/controller.py (Tuần 2 – Mốc M2) sử dụng Mock AI & Mock DB."""

from datetime import datetime, timedelta
from pathlib import Path
import tempfile
from unittest.mock import patch

import numpy as np

import config
from core import controller
from core.postprocess import make_plate_key


class MockDB:
    """Giả lập database/db.py đúng Interface Contract để test độc lập controller.py."""

    def __init__(self) -> None:
        self.capacity_available = {"car": True, "motorbike": True, "unknown": True}
        self.monthly_tickets: dict[str, dict] = {}
        self.sessions: dict[int, dict] = {}
        self.logs: list[dict] = []
        self._next_id = 1

    def check_capacity(self, vehicle_type: str) -> dict:
        avail = self.capacity_available.get(vehicle_type, True)
        used = sum(1 for s in self.sessions.values() if s["status"] == "IN" and s["vehicle_type"] == vehicle_type)
        return {"available": avail, "used": used, "max_cap": 30 if avail else used, "vehicle_type": vehicle_type}

    def get_monthly_ticket(self, plate_number: str) -> dict | None:
        return self.monthly_tickets.get(make_plate_key(plate_number))

    def create_entry_session(
        self, plate: str, vehicle_type: str, img_path: str, mode: str, conf: float, is_monthly: bool = False
    ) -> int:
        sid = self._next_id
        self._next_id += 1
        self.sessions[sid] = {
            "id": sid,
            "plate_number": plate,
            "plate_key": make_plate_key(plate),
            "vehicle_type": vehicle_type,
            "entry_time": (datetime.now() - timedelta(hours=2)).isoformat(timespec="seconds"),
            "exit_time": None,
            "entry_image_path": img_path,
            "exit_image_path": None,
            "entry_mode": mode,
            "exit_mode": None,
            "ocr_conf": conf,
            "is_monthly": is_monthly,
            "fee": 0,
            "status": "IN",
        }
        return sid

    @staticmethod
    def _edit_distance(a: str, b: str) -> int:
        if len(a) != len(b):
            return abs(len(a) - len(b)) + sum(x != y for x, y in zip(a, b))
        return sum(x != y for x, y in zip(a, b))

    def find_active_session(self, plate: str, fuzzy: bool = True) -> dict | None:
        key = make_plate_key(plate)
        for s in self.sessions.values():
            if s["status"] == "IN" and s["plate_key"] == key:
                return {**s, "exact_match": True}
        if fuzzy:
            cands = self.find_candidate_sessions(key, max_dist=2)
            if cands:
                return {**cands[0], "exact_match": False}
        return None

    def find_candidate_sessions(self, plate: str, max_dist: int = 2) -> list[dict]:
        key = make_plate_key(plate)
        out = []
        for s in self.sessions.values():
            if s["status"] == "IN":
                d = self._edit_distance(key, s["plate_key"])
                if 0 < d <= max_dist:
                    out.append({**s, "distance": d})
        return sorted(out, key=lambda x: x["distance"])

    def calculate_fee(self, session: dict, exit_time: datetime) -> int:
        _ = exit_time
        if session.get("is_monthly"):
            return 0
        return 20000 if session.get("vehicle_type") == "car" else 5000

    def complete_exit_session(self, session_id: int, exit_img_path: str, fee: int, mode: str) -> dict:
        s = self.sessions[session_id]
        s["exit_time"] = datetime.now().isoformat(timespec="seconds")
        s["exit_image_path"] = exit_img_path
        s["fee"] = fee
        s["exit_mode"] = mode
        s["status"] = "OUT"
        return s

    def list_active_sessions(self, keyword: str = "") -> list[dict]:
        key = make_plate_key(keyword)
        return [s for s in self.sessions.values() if s["status"] == "IN" and (not key or key in s["plate_key"])]

    def write_log(self, event_type: str, message: str, plate: str | None = None, user: str = "staff") -> None:
        self.logs.append({"event_type": event_type, "message": message, "plate": plate, "user": user})


def _dummy_img() -> np.ndarray:
    return np.full((120, 240, 3), 200, dtype=np.uint8)


def _mock_det(vehicle_type="car", plate_conf=0.95, has_plate=True):
    img = _dummy_img()
    return {
        "vehicle_type": vehicle_type,
        "vehicle_conf": 0.96,
        "plate_crop": img if has_plate else None,
        "plate_bbox": (10, 10, 200, 100) if has_plate else None,
        "plate_conf": plate_conf if has_plate else 0.0,
        "annotated_image": img,
    }


def _mock_ocr(plate="30A-123.45", conf=0.93, valid=True):
    return {
        "raw_text": make_plate_key(plate),
        "plate_number": plate,
        "plate_key": make_plate_key(plate),
        "ocr_conf": conf,
        "is_valid_format": valid,
        "line_type": "1-line",
        "processed_crop": _dummy_img(),
    }


def run_all_tests() -> None:
    with tempfile.TemporaryDirectory() as tmp_dir:
        mock_db = MockDB()
        mock_db.monthly_tickets["29B199999"] = {"id": 10, "plate_key": "29B199999", "owner": "Nguyen Van A"}

        with patch.object(config, "CAPTURES_DIR", Path(tmp_dir)), patch.object(controller, "db_mod", mock_db):
            img = _dummy_img()

            # 1. Làn Vào: AUTO_OPEN (vé lượt)
            with patch.object(controller.detector_mod, "detect_vehicle_and_plate", return_value=_mock_det("car", 0.95)), \
                 patch.object(controller.ocr_mod, "recognize_plate", return_value=_mock_ocr("30A-123.45", 0.94, True)):
                res = controller.process_entry(img)
                assert res["decision"] == "AUTO_OPEN", res
                assert res["barrier_state"] == "OPEN"
                assert res["session_id"] == 1
                assert res["is_monthly"] is False
                assert Path(res["entry_image_path"]).exists()

            # 2. Làn Vào: DENY khi xe đã có trong bãi (trùng biển)
            with patch.object(controller.detector_mod, "detect_vehicle_and_plate", return_value=_mock_det("car", 0.95)), \
                 patch.object(controller.ocr_mod, "recognize_plate", return_value=_mock_ocr("30A-123.45", 0.94, True)):
                res = controller.process_entry(img)
                assert res["decision"] == "DENY", res
                assert res["barrier_state"] == "CLOSED"

            # 3. Làn Vào: AUTO_OPEN (vé tháng)
            with patch.object(controller.detector_mod, "detect_vehicle_and_plate", return_value=_mock_det("motorbike", 0.96)), \
                 patch.object(controller.ocr_mod, "recognize_plate", return_value=_mock_ocr("29B1-999.99", 0.95, True)):
                res = controller.process_entry(img)
                assert res["decision"] == "AUTO_OPEN"
                assert res["is_monthly"] is True
                assert res["session_id"] == 2

            # 4. Làn Vào: MANUAL_CONFIRM khi độ tin cậy < AUTO_THRESHOLD
            with patch.object(controller.detector_mod, "detect_vehicle_and_plate", return_value=_mock_det("car", 0.92)), \
                 patch.object(controller.ocr_mod, "recognize_plate", return_value=_mock_ocr("51G-888.88", 0.62, True)):
                res = controller.process_entry(img)
                assert res["decision"] == "MANUAL_CONFIRM", res
                assert res["barrier_state"] == "CLOSED"
                assert res["session_id"] is None

            # 5. Làn Vào: MANUAL_CONFIRM khi plate_crop is None
            with patch.object(controller.detector_mod, "detect_vehicle_and_plate", return_value=_mock_det("car", 0.0, has_plate=False)):
                res = controller.process_entry(img)
                assert res["decision"] == "MANUAL_CONFIRM"
                assert res["plate_crop"] is None

            # 6. Làn Vào: DENY khi bãi hết chỗ
            mock_db.capacity_available["car"] = False
            with patch.object(controller.detector_mod, "detect_vehicle_and_plate", return_value=_mock_det("car", 0.95)), \
                 patch.object(controller.ocr_mod, "recognize_plate", return_value=_mock_ocr("51G-777.77", 0.96, True)):
                res = controller.process_entry(img)
                assert res["decision"] == "DENY"
            mock_db.capacity_available["car"] = True

            # 7. Làn Ra: MANUAL_CONFIRM + candidates khi OCR đọc lệch 1 ký tự (30A-123.46 vs 30A-123.45)
            with patch.object(controller.detector_mod, "detect_vehicle_and_plate", return_value=_mock_det("car", 0.95)), \
                 patch.object(controller.ocr_mod, "recognize_plate", return_value=_mock_ocr("30A-123.46", 0.91, True)):
                res = controller.process_exit(img)
                assert res["decision"] == "MANUAL_CONFIRM", res
                assert res["exact_match"] is False
                assert len(res["candidates"]) == 1
                assert res["candidates"][0]["plate_key"] == "30A12345"

            # 8. Làn Ra: AUTO_OPEN khi khớp chính xác & đủ ngưỡng
            with patch.object(controller.detector_mod, "detect_vehicle_and_plate", return_value=_mock_det("car", 0.96)), \
                 patch.object(controller.ocr_mod, "recognize_plate", return_value=_mock_ocr("30A-123.45", 0.94, True)):
                res = controller.process_exit(img)
                assert res["decision"] == "AUTO_OPEN", res
                assert res["exact_match"] is True
                assert res["fee"] == 20000
                assert res["barrier_state"] == "OPEN"
                assert Path(res["exit_image_path"]).exists()

            # 9. Xác nhận thủ công Làn Vào & Làn Ra
            m_in = controller.confirm_manual_entry("51G-888.88", "car", img, note="Bien mo, nhan vien sua tay")
            assert m_in["status"] == "OPENED_MANUAL"
            assert m_in["barrier_state"] == "OPEN"
            sid = m_in["session_id"]

            m_out = controller.confirm_manual_exit(sid, "51G-888.88", img, note="Doi chieu anh khop")
            assert m_out["status"] == "OPENED_MANUAL"
            assert m_out["fee"] == 20000
            assert mock_db.sessions[sid]["status"] == "OUT"

            # 10. process_video (danh sách khung hình & nguồn rỗng)
            with patch.object(controller.detector_mod, "select_best_frame", return_value=(img, _mock_det("motorbike", 0.95))), \
                 patch.object(controller.detector_mod, "detect_vehicle_and_plate", return_value=_mock_det("motorbike", 0.95)), \
                 patch.object(controller.ocr_mod, "recognize_plate", return_value=_mock_ocr("29B1-999.99", 0.96, True)):
                v_out = controller.process_video([img, img], lane="OUT")
                assert v_out["decision"] == "AUTO_OPEN"
                assert v_out["fee"] == 0  # vé tháng

            with patch.object(controller.detector_mod, "select_best_frame", return_value=(None, _mock_det("unknown", 0.0, False))):
                v_empty = controller.process_video([], lane="IN")
                assert v_empty["decision"] == "MANUAL_CONFIRM"

            assert len(mock_db.logs) >= 8, "Phải ghi đầy đủ nhật ký sự kiện vào system_logs"
            print(f"PASS ALL 10 CONTROLLER TESTS! (Total logs recorded: {len(mock_db.logs)})")


if __name__ == "__main__":
    run_all_tests()
