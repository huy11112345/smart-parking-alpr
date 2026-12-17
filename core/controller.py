"""TV1: Bộ điều phối trung tâm cho luồng Làn Vào / Làn Ra (Tự động vs Bán tự động)."""

from datetime import datetime
from pathlib import Path
from typing import Any

from config import AUTO_THRESHOLD, CAPTURES_DIR
from core.detector import detect_vehicle_and_plate, select_best_frame
from core.ocr import recognize_plate
from core.postprocess import make_plate_key


def save_capture(image_bgr: Any, lane: str) -> str:
    """Tạo đường dẫn lưu ảnh chuẩn storage/captures/YYYYMMDD/{IN|OUT}_{timestamp}.jpg.

    TODO(TV1): Ghi ảnh image_bgr ra đĩa bằng cv2.imwrite() trước khi gọi database/db.py.
    """
    now = datetime.now()
    day_dir: Path = CAPTURES_DIR / now.strftime("%Y%m%d")
    day_dir.mkdir(parents=True, exist_ok=True)
    file_path = day_dir / f"{lane.upper()}_{now.strftime('%H%M%S_%f')}.jpg"
    _ = image_bgr
    return str(file_path)


def process_entry(image_bgr: Any, auto_threshold: float = AUTO_THRESHOLD) -> dict[str, Any]:
    """Xử lý xe vào bãi: nhận diện xe + biển số -> quyết định AUTO_OPEN / MANUAL_CONFIRM / DENY.

    Quy ước:
        - Nếu plate_crop is None luôn chuyển MANUAL_CONFIRM.
        - Lưu ảnh vào storage/captures/YYYYMMDD/ trước khi gọi DB.
        - Mọi truy vấn DB dùng plate_key từ make_plate_key().
    TODO(TV1): Kết nối với database/db.py (check_capacity, get_monthly_ticket, create_entry_session, write_log).
    """
    det = detect_vehicle_and_plate(image_bgr)
    if det["plate_crop"] is None:
        return {
            "decision": "MANUAL_CONFIRM",
            "reason": "Không phát hiện được vùng biển số",
            "vehicle_type": det["vehicle_type"],
            "plate_number": "",
            "plate_key": "",
            "ocr_conf": 0.0,
            "is_monthly": False,
            "session_id": None,
            "barrier_state": "CLOSED",
            "annotated_image": det["annotated_image"],
            "plate_crop": None,
        }

    ocr = recognize_plate(det["plate_crop"])
    conf = min(det["plate_conf"], ocr["ocr_conf"])
    decision = "AUTO_OPEN" if (ocr["is_valid_format"] and conf >= auto_threshold) else "MANUAL_CONFIRM"

    return {
        "decision": decision,
        "reason": "Đạt ngưỡng tự động (Mock)" if decision == "AUTO_OPEN" else "Cần nhân viên xác nhận",
        "vehicle_type": det["vehicle_type"],
        "plate_number": ocr["plate_number"],
        "plate_key": make_plate_key(ocr["plate_number"]),
        "ocr_conf": ocr["ocr_conf"],
        "is_monthly": False,
        "session_id": None,
        "barrier_state": "OPEN" if decision == "AUTO_OPEN" else "CLOSED",
        "annotated_image": det["annotated_image"],
        "plate_crop": det["plate_crop"],
    }


def process_exit(image_bgr: Any, auto_threshold: float = AUTO_THRESHOLD) -> dict[str, Any]:
    """Xử lý xe ra bãi: nhận diện biển số, đối chiếu phiên đang gửi, tính phí và mở cổng.

    TODO(TV1): Kết nối với database/db.py (find_active_session, find_candidate_sessions,
    calculate_fee, complete_exit_session, write_log).
    """
    det = detect_vehicle_and_plate(image_bgr)
    if det["plate_crop"] is None:
        return {
            "decision": "MANUAL_CONFIRM",
            "reason": "Không phát hiện được vùng biển số lúc ra",
            "vehicle_type": det["vehicle_type"],
            "plate_number": "",
            "plate_key": "",
            "ocr_conf": 0.0,
            "fee": 0,
            "duration_minutes": 0,
            "entry_image_path": None,
            "exit_image_path": None,
            "matched_session": None,
            "exact_match": False,
            "candidates": [],
            "barrier_state": "CLOSED",
            "annotated_image": det["annotated_image"],
            "plate_crop": None,
        }

    ocr = recognize_plate(det["plate_crop"])
    _ = auto_threshold

    return {
        "decision": "MANUAL_CONFIRM",
        "reason": "Chế độ khung mẫu — chờ TV4 hoàn thiện CSDL đối chiếu",
        "vehicle_type": det["vehicle_type"],
        "plate_number": ocr["plate_number"],
        "plate_key": make_plate_key(ocr["plate_number"]),
        "ocr_conf": ocr["ocr_conf"],
        "fee": 0,
        "duration_minutes": 0,
        "entry_image_path": None,
        "exit_image_path": None,
        "matched_session": None,
        "exact_match": False,
        "candidates": [],
        "barrier_state": "CLOSED",
        "annotated_image": det["annotated_image"],
        "plate_crop": det["plate_crop"],
    }


def process_video(source: Any, lane: str = "IN", auto_threshold: float = AUTO_THRESHOLD) -> dict[str, Any]:
    """Xử lý nguồn video (file tạm từ Streamlit): lấy mẫu khung -> select_best_frame() -> luồng Vào/Ra.

    TODO(TV1): Đọc khung hình 3-5 fps bằng cv2.VideoCapture(source), truyền sang select_best_frame().
    """
    frames = source if isinstance(source, list) else []
    best_frame, _ = select_best_frame(frames)
    if lane.upper() == "OUT":
        return process_exit(best_frame, auto_threshold=auto_threshold)
    return process_entry(best_frame, auto_threshold=auto_threshold)


def confirm_manual_entry(plate: str, vehicle_type: str, image_bgr: Any, note: str = "") -> dict[str, Any]:
    """Xác nhận thủ công xe vào bãi ở chế độ bán tự động.

    TODO(TV1): Lưu ảnh qua save_capture(), gọi create_entry_session() và write_log().
    """
    return {
        "status": "OPENED_MANUAL",
        "barrier_state": "OPEN",
        "plate_number": plate,
        "plate_key": make_plate_key(plate),
        "vehicle_type": vehicle_type,
        "note": note,
    }


def confirm_manual_exit(session_id: int, final_plate: str, image_bgr: Any, note: str = "") -> dict[str, Any]:
    """Xác nhận thủ công xe ra bãi và thu phí ở chế độ bán tự động.

    TODO(TV1): Lưu ảnh qua save_capture(), gọi complete_exit_session() và write_log().
    """
    return {
        "status": "OPENED_MANUAL",
        "barrier_state": "OPEN",
        "session_id": session_id,
        "plate_number": final_plate,
        "plate_key": make_plate_key(final_plate),
        "note": note,
    }
