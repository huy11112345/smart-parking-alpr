"""TV1: Bộ điều phối trung tâm cho luồng Làn Vào / Làn Ra (Tự động vs Bán tự động)."""

from typing import Any

from core.detector import detect_vehicle_and_plate
from core.ocr import recognize_plate


def process_entry(image_bgr: Any, auto_threshold: float = 0.85) -> dict[str, Any]:
    """Xử lý xe vào bãi: nhận diện xe + biển số -> quyết định AUTO_OPEN / MANUAL_CONFIRM / DENY.

    TODO(TV1): Kết nối với database/db.py (check_capacity, get_monthly_ticket, create_entry_session).
    """
    det = detect_vehicle_and_plate(image_bgr)
    ocr = recognize_plate(det["plate_crop"]) if det["plate_crop"] is not None else {
        "raw_text": "",
        "plate_number": "",
        "ocr_conf": 0.0,
        "is_valid_format": False,
        "line_type": "unknown",
        "processed_crop": None,
    }

    conf = min(det["plate_conf"], ocr["ocr_conf"])
    decision = "AUTO_OPEN" if (ocr["is_valid_format"] and conf >= auto_threshold) else "MANUAL_CONFIRM"

    return {
        "decision": decision,
        "reason": "Đạt ngưỡng tự động (Mock)" if decision == "AUTO_OPEN" else "Cần nhân viên xác nhận",
        "vehicle_type": det["vehicle_type"],
        "plate_number": ocr["plate_number"],
        "ocr_conf": ocr["ocr_conf"],
        "is_monthly": False,
        "session_id": None,
        "annotated_image": det["annotated_image"],
        "plate_crop": det["plate_crop"],
    }


def process_exit(image_bgr: Any, auto_threshold: float = 0.85) -> dict[str, Any]:
    """Xử lý xe ra bãi: nhận diện biển số, đối chiếu phiên đang gửi, tính phí và mở cổng.

    TODO(TV1): Kết nối với database/db.py (find_active_session, calculate_fee, complete_exit_session).
    """
    det = detect_vehicle_and_plate(image_bgr)
    ocr = recognize_plate(det["plate_crop"]) if det["plate_crop"] is not None else {
        "raw_text": "",
        "plate_number": "",
        "ocr_conf": 0.0,
        "is_valid_format": False,
        "line_type": "unknown",
        "processed_crop": None,
    }

    return {
        "decision": "MANUAL_CONFIRM",
        "reason": "Chế độ khung mẫu — chờ TV4 hoàn thiện CSDL đối chiếu",
        "vehicle_type": det["vehicle_type"],
        "plate_number": ocr["plate_number"],
        "ocr_conf": ocr["ocr_conf"],
        "fee": 0,
        "duration_minutes": 0,
        "entry_image_path": None,
        "matched_session": None,
        "annotated_image": det["annotated_image"],
        "plate_crop": det["plate_crop"],
    }


def confirm_manual_entry(plate: str, vehicle_type: str, image_bgr: Any, note: str = "") -> dict[str, Any]:
    """Xác nhận thủ công xe vào bãi ở chế độ bán tự động.

    TODO(TV1): Lưu ảnh vào storage/captures/ và ghi phiên vào SQLite + system_logs.
    """
    return {"status": "OPENED_MANUAL", "plate_number": plate, "vehicle_type": vehicle_type, "note": note}


def confirm_manual_exit(session_id: int, final_plate: str, image_bgr: Any, note: str = "") -> dict[str, Any]:
    """Xác nhận thủ công xe ra bãi và thu phí ở chế độ bán tự động.

    TODO(TV1): Cập nhật complete_exit_session() và ghi system_logs.
    """
    return {"status": "OPENED_MANUAL", "session_id": session_id, "plate_number": final_plate, "note": note}
