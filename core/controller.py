"""TV1: Bộ điều phối trung tâm cho luồng Làn Vào / Làn Ra (Tự động vs Bán tự động)."""

from datetime import datetime
from pathlib import Path
from typing import Any

import cv2
import numpy as np

import config
from core import detector as detector_mod
from core import ocr as ocr_mod
from core.postprocess import make_plate_key
from database import db as db_mod


def _safe_log(event_type: str, message: str, plate: str | None = None, user: str = "system") -> None:
    """Ghi nhật ký hệ thống an toàn, không làm gián đoạn luồng chính nếu DB chưa khởi tạo."""
    try:
        db_mod.write_log(event_type=event_type, message=message, plate=plate, user=user)
    except Exception:
        pass


def _calc_duration_minutes(entry_time: Any, exit_time: datetime) -> int:
    """Tính thời gian gửi xe (phút) từ entry_time (ISO string hoặc datetime) đến exit_time."""
    if not entry_time:
        return 0
    try:
        start_dt = entry_time if isinstance(entry_time, datetime) else datetime.fromisoformat(str(entry_time))
        delta_sec = max(0.0, (exit_time - start_dt).total_seconds())
        return int(round(delta_sec / 60.0))
    except Exception:
        return 0


def save_capture(image_bgr: Any, lane: str) -> str:
    """Lưu ảnh chụp vào/ra tại storage/captures/YYYYMMDD/{IN|OUT}_{timestamp}.jpg.

    Trả về đường dẫn chuỗi tương đối/tuyệt đối đã lưu, hoặc "" nếu ảnh rỗng.
    """
    if image_bgr is None or not isinstance(image_bgr, np.ndarray) or image_bgr.size == 0:
        return ""

    now = datetime.now()
    day_dir: Path = Path(config.CAPTURES_DIR) / now.strftime("%Y%m%d")
    day_dir.mkdir(parents=True, exist_ok=True)

    lane_tag = "OUT" if str(lane).upper() == "OUT" else "IN"
    file_path = day_dir / f"{lane_tag}_{now.strftime('%H%M%S_%f')}.jpg"

    ok = cv2.imwrite(str(file_path), image_bgr)
    return str(file_path) if ok else ""


def process_entry(image_bgr: Any, auto_threshold: float | None = None) -> dict[str, Any]:
    """Xử lý xe vào bãi (Làn Vào):
    1. Phát hiện loại xe + vùng biển số (TV2).
    2. Lưu ảnh chụp vào storage/captures/YYYYMMDD/ trước khi ghi DB.
    3. Nếu không tìm thấy biển số (plate_crop is None) -> luôn chuyển MANUAL_CONFIRM.
    4. Đọc & chuẩn hóa biển số VN (TV3), sinh plate_key.
    5. Kiểm tra sức chứa, trùng xe đang trong bãi, vé tháng (TV4).
    6. Phân luồng quyết định: AUTO_OPEN | MANUAL_CONFIRM | DENY.
    """
    threshold = float(config.AUTO_THRESHOLD if auto_threshold is None else auto_threshold)
    det = detector_mod.detect_vehicle_and_plate(image_bgr)

    vehicle_type = det.get("vehicle_type", "unknown")
    plate_crop = det.get("plate_crop")
    plate_conf = float(det.get("plate_conf", 0.0))
    annotated_image = det.get("annotated_image", image_bgr)

    entry_image_path = save_capture(image_bgr, "IN")

    # Không phát hiện được biển số -> luôn chuyển Bán tự động
    if plate_crop is None:
        reason = "Không phát hiện được vùng biển số — chuyển chế độ bán tự động."
        _safe_log("MANUAL_CONFIRM", f"[Làn Vào] {reason}", plate=None, user="system")
        return {
            "decision": "MANUAL_CONFIRM",
            "reason": reason,
            "vehicle_type": vehicle_type,
            "plate_number": "",
            "plate_key": "",
            "ocr_conf": 0.0,
            "plate_conf": round(plate_conf, 2),
            "is_monthly": False,
            "session_id": None,
            "entry_image_path": entry_image_path,
            "barrier_state": "CLOSED",
            "annotated_image": annotated_image,
            "plate_crop": None,
        }

    ocr = ocr_mod.recognize_plate(plate_crop)
    plate_number = str(ocr.get("plate_number", "") or "")
    plate_key = make_plate_key(plate_number)
    ocr_conf = float(ocr.get("ocr_conf", 0.0))
    is_valid_format = bool(ocr.get("is_valid_format", False))
    combined_conf = min(plate_conf, ocr_conf)

    # 1. Kiểm tra sức chứa bãi theo loại xe (chỉ kiểm tra khi đã phân loại được car / motorbike)
    if vehicle_type in ("car", "motorbike"):
        cap = db_mod.check_capacity(vehicle_type)
        if not cap.get("available", True):
            reason = f"Bãi đỗ xe đã hết chỗ cho loại xe '{vehicle_type}' ({cap.get('used', 0)}/{cap.get('max_cap', 0)})."
            _safe_log("DENY", f"[Làn Vào] {reason}", plate=plate_key or None, user="system")
            return {
                "decision": "DENY",
                "reason": reason,
                "vehicle_type": vehicle_type,
                "plate_number": plate_number,
                "plate_key": plate_key,
                "ocr_conf": round(ocr_conf, 2),
                "plate_conf": round(plate_conf, 2),
                "is_monthly": False,
                "session_id": None,
                "entry_image_path": entry_image_path,
                "barrier_state": "CLOSED",
                "annotated_image": annotated_image,
                "plate_crop": plate_crop,
            }

    # 2. Kiểm tra xe đã có phiên đang gửi trong bãi (trùng biển)
    if plate_key:
        existing = db_mod.find_active_session(plate_key, fuzzy=False)
        if existing is not None:
            reason = f"Biển số {plate_number} hiện đang có phiên gửi trong bãi (ID #{existing.get('id')})."
            _safe_log("DENY", f"[Làn Vào] {reason}", plate=plate_key, user="system")
            return {
                "decision": "DENY",
                "reason": reason,
                "vehicle_type": vehicle_type,
                "plate_number": plate_number,
                "plate_key": plate_key,
                "ocr_conf": round(ocr_conf, 2),
                "plate_conf": round(plate_conf, 2),
                "is_monthly": bool(existing.get("is_monthly", False)),
                "session_id": existing.get("id"),
                "entry_image_path": entry_image_path,
                "barrier_state": "CLOSED",
                "annotated_image": annotated_image,
                "plate_crop": plate_crop,
            }

    # 3. Kiểm tra vé tháng
    ticket = db_mod.get_monthly_ticket(plate_key) if plate_key else None
    is_monthly = ticket is not None

    # 4. Phân luồng Tự động vs Bán tự động (bắt buộc xác định được car/motorbike mới tự động mở)
    if vehicle_type in ("car", "motorbike") and is_valid_format and plate_key and combined_conf >= threshold:
        session_id = db_mod.create_entry_session(
            plate=plate_number,
            vehicle_type=vehicle_type,
            img_path=entry_image_path,
            mode="AUTO",
            conf=round(combined_conf, 2),
            is_monthly=is_monthly,
        )
        ticket_label = "vé tháng" if is_monthly else "vé lượt"
        reason = f"Tự động mở cổng Làn Vào ({ticket_label}, độ tin cậy {combined_conf:.2f} >= {threshold:.2f})."
        _safe_log("AUTO_OPEN", f"[Làn Vào] {plate_number} ({vehicle_type}) — {reason}", plate=plate_key, user="system")
        return {
            "decision": "AUTO_OPEN",
            "reason": reason,
            "vehicle_type": vehicle_type,
            "plate_number": plate_number,
            "plate_key": plate_key,
            "ocr_conf": round(ocr_conf, 2),
            "plate_conf": round(plate_conf, 2),
            "is_monthly": is_monthly,
            "session_id": session_id,
            "entry_image_path": entry_image_path,
            "barrier_state": "OPEN",
            "annotated_image": annotated_image,
            "plate_crop": plate_crop,
        }

    # Chuyển Bán tự động
    if vehicle_type not in ("car", "motorbike"):
        reason = "Chưa xác định được loại xe (ô tô / xe máy) — cần nhân viên chọn loại xe và xác nhận."
    elif not is_valid_format or not plate_key:
        reason = f"Biển số '{plate_number}' không đúng định dạng Việt Nam — cần nhân viên kiểm tra."
    else:
        reason = f"Độ tin cậy ({combined_conf:.2f}) thấp hơn ngưỡng tự động ({threshold:.2f}) — cần nhân viên xác nhận."

    _safe_log("MANUAL_CONFIRM", f"[Làn Vào] {reason}", plate=plate_key or None, user="system")
    return {
        "decision": "MANUAL_CONFIRM",
        "reason": reason,
        "vehicle_type": vehicle_type,
        "plate_number": plate_number,
        "plate_key": plate_key,
        "ocr_conf": round(ocr_conf, 2),
        "plate_conf": round(plate_conf, 2),
        "is_monthly": is_monthly,
        "session_id": None,
        "entry_image_path": entry_image_path,
        "barrier_state": "CLOSED",
        "annotated_image": annotated_image,
        "plate_crop": plate_crop,
    }


def process_exit(image_bgr: Any, auto_threshold: float | None = None) -> dict[str, Any]:
    """Xử lý xe ra bãi (Làn Ra):
    1. Phát hiện xe + biển số (TV2) & lưu ảnh chụp ra.
    2. Đọc & chuẩn hóa biển số VN (TV3), tra cứu bằng plate_key.
    3. Đối khớp phiên đang gửi (chính xác hoặc danh sách ứng viên lệch 1-2 ký tự).
    4. Tính thời gian gửi & cước phí; tự động mở cổng nếu khớp chính xác & đủ ngưỡng,
       ngược lại chuyển MANUAL_CONFIRM kèm ảnh lúc vào và danh sách ứng viên.
    """
    threshold = float(config.AUTO_THRESHOLD if auto_threshold is None else auto_threshold)
    det = detector_mod.detect_vehicle_and_plate(image_bgr)

    vehicle_type = det.get("vehicle_type", "unknown")
    plate_crop = det.get("plate_crop")
    plate_conf = float(det.get("plate_conf", 0.0))
    annotated_image = det.get("annotated_image", image_bgr)

    exit_image_path = save_capture(image_bgr, "OUT")

    if plate_crop is None:
        reason = "Không phát hiện được vùng biển số tại Làn Ra — chuyển chế độ bán tự động."
        _safe_log("MANUAL_CONFIRM", f"[Làn Ra] {reason}", plate=None, user="system")
        return {
            "decision": "MANUAL_CONFIRM",
            "reason": reason,
            "vehicle_type": vehicle_type,
            "plate_number": "",
            "plate_key": "",
            "ocr_conf": 0.0,
            "plate_conf": round(plate_conf, 2),
            "fee": 0,
            "duration_minutes": 0,
            "entry_image_path": None,
            "exit_image_path": exit_image_path,
            "matched_session": None,
            "exact_match": False,
            "candidates": [],
            "barrier_state": "CLOSED",
            "annotated_image": annotated_image,
            "plate_crop": None,
        }

    ocr = ocr_mod.recognize_plate(plate_crop)
    plate_number = str(ocr.get("plate_number", "") or "")
    plate_key = make_plate_key(plate_number)
    ocr_conf = float(ocr.get("ocr_conf", 0.0))
    is_valid_format = bool(ocr.get("is_valid_format", False))
    combined_conf = min(plate_conf, ocr_conf)

    # Đối khớp phiên đang gửi trong bãi
    matched = db_mod.find_active_session(plate_key, fuzzy=True) if plate_key else None
    candidates = db_mod.find_candidate_sessions(plate_key) if plate_key else []

    exact_match = False
    if matched is not None:
        if "exact_match" in matched:
            exact_match = bool(matched["exact_match"])
        else:
            matched_key = make_plate_key(matched.get("plate_key") or matched.get("plate_number", ""))
            exact_match = bool(plate_key and matched_key == plate_key)

    exit_time = datetime.now()
    fee = db_mod.calculate_fee(matched, exit_time) if matched is not None else 0
    duration_minutes = _calc_duration_minutes(matched.get("entry_time"), exit_time) if matched is not None else 0
    entry_image_path = matched.get("entry_image_path") if matched is not None else None

    # Tự động mở cổng Làn Ra chỉ khi khớp chính xác + đúng định dạng + đủ ngưỡng tin cậy
    if matched is not None and exact_match and is_valid_format and combined_conf >= threshold:
        db_mod.complete_exit_session(
            session_id=int(matched["id"]),
            exit_img_path=exit_image_path,
            fee=int(fee),
            mode="AUTO",
        )
        reason = f"Khớp chính xác biển số {plate_number} — tự động mở cổng Làn Ra (phí: {fee:,} đ)."
        _safe_log("AUTO_OPEN", f"[Làn Ra] {reason}", plate=plate_key, user="system")
        return {
            "decision": "AUTO_OPEN",
            "reason": reason,
            "vehicle_type": matched.get("vehicle_type", vehicle_type),
            "plate_number": plate_number,
            "plate_key": plate_key,
            "ocr_conf": round(ocr_conf, 2),
            "plate_conf": round(plate_conf, 2),
            "fee": int(fee),
            "duration_minutes": duration_minutes,
            "entry_image_path": entry_image_path,
            "exit_image_path": exit_image_path,
            "matched_session": matched,
            "exact_match": True,
            "candidates": candidates,
            "barrier_state": "OPEN",
            "annotated_image": annotated_image,
            "plate_crop": plate_crop,
        }

    # Chuyển Bán tự động với lý do rõ ràng
    if matched is None:
        if candidates:
            reason = f"Không khớp chính xác '{plate_number}', tìm thấy {len(candidates)} gợi ý gần đúng — cần đối chiếu ảnh."
        else:
            reason = f"Không tìm thấy phiên gửi đang hoạt động cho biển '{plate_number}' — cần nhân viên kiểm tra."
    elif not exact_match:
        reason = (
            f"Biển đọc được '{plate_number}' chỉ khớp gần đúng với '{matched.get('plate_number')}' "
            "— cần nhân viên đối chiếu ảnh Vào/Ra."
        )
    elif not is_valid_format:
        reason = f"Biển '{plate_number}' sai định dạng chuẩn VN — cần nhân viên xác nhận."
    else:
        reason = f"Độ tin cậy ({combined_conf:.2f}) thấp hơn ngưỡng ({threshold:.2f}) — cần nhân viên đối chiếu ảnh Vào/Ra."

    _safe_log("MANUAL_CONFIRM", f"[Làn Ra] {reason}", plate=plate_key or None, user="system")
    return {
        "decision": "MANUAL_CONFIRM",
        "reason": reason,
        "vehicle_type": matched.get("vehicle_type", vehicle_type) if matched else vehicle_type,
        "plate_number": plate_number,
        "plate_key": plate_key,
        "ocr_conf": round(ocr_conf, 2),
        "plate_conf": round(plate_conf, 2),
        "fee": int(fee),
        "duration_minutes": duration_minutes,
        "entry_image_path": entry_image_path,
        "exit_image_path": exit_image_path,
        "matched_session": matched,
        "exact_match": exact_match,
        "candidates": candidates,
        "barrier_state": "CLOSED",
        "annotated_image": annotated_image,
        "plate_crop": plate_crop,
    }


def _extract_video_frames(source: Any, sample_fps: float = 4.0, max_frames: int = 30) -> list[np.ndarray]:
    """Lấy mẫu khung hình (3-5 fps) từ danh sách frame hoặc đường dẫn file video."""
    if isinstance(source, list):
        return [f for f in source if isinstance(f, np.ndarray) and f.size > 0][:max_frames]

    if not source:
        return []

    cap = cv2.VideoCapture(str(source))
    if not cap.isOpened():
        return []

    frames: list[np.ndarray] = []
    try:
        native_fps = float(cap.get(cv2.CAP_PROP_FPS) or 0.0)
        step = max(1, int(round(native_fps / sample_fps))) if native_fps > 0 else 5
        idx = 0
        while len(frames) < max_frames:
            ok, frame = cap.read()
            if not ok or frame is None:
                break
            if idx % step == 0:
                frames.append(frame)
            idx += 1
    finally:
        cap.release()
    return frames


def process_video(
    source: Any,
    lane: str = "IN",
    auto_threshold: float | None = None,
    sample_fps: float = 4.0,
    max_frames: int = 30,
) -> dict[str, Any]:
    """Xử lý nguồn video (file tạm từ Streamlit hoặc danh sách khung hình):
    Lấy mẫu 3-5 fps -> gọi detector.select_best_frame() -> chạy process_entry/process_exit.
    """
    frames = _extract_video_frames(source, sample_fps=sample_fps, max_frames=max_frames)
    best_frame, _ = detector_mod.select_best_frame(frames)

    is_out = str(lane).upper() == "OUT"
    if best_frame is None:
        reason = "Không trích xuất được khung hình hợp lệ từ nguồn video."
        _safe_log("MANUAL_CONFIRM", f"[Video {'Làn Ra' if is_out else 'Làn Vào'}] {reason}", user="system")
        base = {
            "decision": "MANUAL_CONFIRM",
            "reason": reason,
            "vehicle_type": "unknown",
            "plate_number": "",
            "plate_key": "",
            "ocr_conf": 0.0,
            "plate_conf": 0.0,
            "barrier_state": "CLOSED",
            "annotated_image": None,
            "plate_crop": None,
        }
        if is_out:
            base.update({
                "fee": 0,
                "duration_minutes": 0,
                "entry_image_path": None,
                "exit_image_path": "",
                "matched_session": None,
                "exact_match": False,
                "candidates": [],
            })
        else:
            base.update({"is_monthly": False, "session_id": None, "entry_image_path": ""})
        return base

    if is_out:
        return process_exit(best_frame, auto_threshold=auto_threshold)
    return process_entry(best_frame, auto_threshold=auto_threshold)


def confirm_manual_entry(
    plate: str,
    vehicle_type: str,
    image_bgr: Any,
    note: str = "",
    entry_image_path: str | None = None,
) -> dict[str, Any]:
    """Xác nhận thủ công xe vào bãi ở chế độ bán tự động."""
    plate_clean = str(plate or "").strip().upper()
    plate_key = make_plate_key(plate_clean)
    vtype = vehicle_type if vehicle_type in config.VALID_VEHICLE_TYPES else "unknown"

    if not plate_key:
        return {
            "status": "DENIED",
            "decision": "DENY",
            "reason": "Biển số nhập thủ công không được để trống.",
            "barrier_state": "CLOSED",
            "plate_number": plate_clean,
            "plate_key": "",
            "vehicle_type": vtype,
            "session_id": None,
            "note": note,
        }

    if vtype not in ("car", "motorbike"):
        return {
            "status": "DENIED",
            "decision": "DENY",
            "reason": "Vui lòng chọn loại xe là ô tô ('car') hoặc xe máy ('motorbike').",
            "barrier_state": "CLOSED",
            "plate_number": plate_clean,
            "plate_key": plate_key,
            "vehicle_type": vtype,
            "session_id": None,
            "note": note,
        }

    cap = db_mod.check_capacity(vtype)
    if not cap.get("available", True):
        reason = f"Không thể mở cổng: bãi đã đầy loại xe '{vtype}'."
        _safe_log("DENY", f"[Thủ công - Làn Vào] {reason}", plate=plate_key, user="staff")
        return {
            "status": "DENIED",
            "decision": "DENY",
            "reason": reason,
            "barrier_state": "CLOSED",
            "plate_number": plate_clean,
            "plate_key": plate_key,
            "vehicle_type": vtype,
            "session_id": None,
            "note": note,
        }

    existing = db_mod.find_active_session(plate_key, fuzzy=False)
    if existing is not None:
        reason = f"Biển số {plate_clean} đang có phiên gửi trong bãi (ID #{existing.get('id')})."
        _safe_log("DENY", f"[Thủ công - Làn Vào] {reason}", plate=plate_key, user="staff")
        return {
            "status": "DENIED",
            "decision": "DENY",
            "reason": reason,
            "barrier_state": "CLOSED",
            "plate_number": plate_clean,
            "plate_key": plate_key,
            "vehicle_type": vtype,
            "session_id": existing.get("id"),
            "note": note,
        }

    img_path = entry_image_path if entry_image_path else save_capture(image_bgr, "IN")
    ticket = db_mod.get_monthly_ticket(plate_key)
    is_monthly = ticket is not None

    session_id = db_mod.create_entry_session(
        plate=plate_clean,
        vehicle_type=vtype,
        img_path=img_path,
        mode="MANUAL",
        conf=1.0,
        is_monthly=is_monthly,
    )
    _safe_log(
        "MANUAL_CONFIRM",
        f"[Thủ công - Làn Vào] Nhân viên xác nhận mở cổng cho {plate_clean} ({vtype}). Ghi chú: {note}",
        plate=plate_key,
        user="staff",
    )
    return {
        "status": "OPENED_MANUAL",
        "decision": "MANUAL_OPEN",
        "reason": "Nhân viên đã xác nhận mở cổng Làn Vào.",
        "barrier_state": "OPEN",
        "session_id": session_id,
        "plate_number": plate_clean,
        "plate_key": plate_key,
        "vehicle_type": vtype,
        "is_monthly": is_monthly,
        "entry_image_path": img_path,
        "note": note,
    }


def confirm_manual_exit(
    session_id: int,
    final_plate: str,
    image_bgr: Any,
    note: str = "",
    exit_image_path: str | None = None,
    fee: int | None = None,
) -> dict[str, Any]:
    """Xác nhận thủ công xe ra bãi và thu phí ở chế độ bán tự động."""
    plate_clean = str(final_plate or "").strip().upper()
    plate_key = make_plate_key(plate_clean)
    img_path = exit_image_path if exit_image_path else save_capture(image_bgr, "OUT")

    final_fee = fee
    if final_fee is None:
        session = db_mod.find_active_session(plate_key, fuzzy=False) if plate_key else None
        if session is None:
            for item in db_mod.list_active_sessions():
                if int(item.get("id", -1)) == int(session_id):
                    session = item
                    break
        final_fee = db_mod.calculate_fee(session, datetime.now()) if session is not None else 0

    completed = db_mod.complete_exit_session(
        session_id=int(session_id),
        exit_img_path=img_path,
        fee=int(final_fee),
        mode="MANUAL",
    )
    _safe_log(
        "MANUAL_CONFIRM",
        f"[Thủ công - Làn Ra] Nhân viên xác nhận mở cổng phiên #{session_id} ({plate_clean}), phí {int(final_fee):,} đ. Ghi chú: {note}",
        plate=plate_key or None,
        user="staff",
    )
    return {
        "status": "OPENED_MANUAL",
        "decision": "MANUAL_OPEN",
        "reason": "Nhân viên đã xác nhận mở cổng Làn Ra.",
        "barrier_state": "OPEN",
        "session_id": int(session_id),
        "plate_number": plate_clean,
        "plate_key": plate_key,
        "fee": int(final_fee),
        "exit_image_path": img_path,
        "completed_session": completed,
        "note": note,
    }
