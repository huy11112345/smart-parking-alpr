"""TV4: Cơ sở dữ liệu SQLite và logic nghiệp vụ bãi đỗ xe."""

from datetime import datetime
from typing import Any

from config import DB_PATH, DEFAULT_CAPACITY, FUZZY_MAX_DISTANCE
from core.postprocess import make_plate_key


def init_db() -> None:
    """Khởi tạo 4 bảng SQLite (parking_sessions, monthly_tickets, pricing_rules, system_logs).

    Quy ước:
        - Bảng parking_sessions và monthly_tickets lưu cả plate_number (hiển thị) và plate_key (index tra cứu).
        - Loại xe chỉ nhận 3 giá trị: "car" | "motorbike" | "unknown".
    TODO(TV4): Cài đặt schema SQLite tại DB_PATH và chèn bảng giá mặc định từ config.DEFAULT_PRICING.
    """
    _ = DB_PATH
    raise NotImplementedError("TODO(TV4): Cài đặt init_db()")


def check_capacity(vehicle_type: str) -> dict[str, Any]:
    """Kiểm tra số chỗ trống còn lại theo loại phương tiện (car / motorbike)."""
    max_cap = DEFAULT_CAPACITY.get(vehicle_type, 50)
    return {"available": True, "used": 0, "max_cap": max_cap, "vehicle_type": vehicle_type}


def get_monthly_ticket(plate_number: str) -> dict[str, Any] | None:
    """Tra cứu vé tháng còn hiệu lực theo plate_key."""
    _ = make_plate_key(plate_number)
    return None


def create_entry_session(
    plate: str,
    vehicle_type: str,
    img_path: str,
    mode: str,
    conf: float,
    is_monthly: bool = False,
) -> int:
    """Tạo phiên gửi xe mới khi xe vào bãi (lưu cả plate_number và plate_key) và trả về session_id."""
    _ = make_plate_key(plate)
    raise NotImplementedError("TODO(TV4): Cài đặt create_entry_session()")


def find_active_session(plate: str, fuzzy: bool = True) -> dict[str, Any] | None:
    """Tìm phiên gửi xe đang ở trong bãi trên plate_key (trả về exact_match=True/False)."""
    _ = (make_plate_key(plate), fuzzy)
    return None


def find_candidate_sessions(plate: str, max_dist: int = FUZZY_MAX_DISTANCE) -> list[dict[str, Any]]:
    """Trả về danh sách ứng viên phiên đang gửi có khoảng cách Levenshtein <= max_dist trên plate_key."""
    _ = (make_plate_key(plate), max_dist)
    return []


def calculate_fee(session: dict[str, Any], exit_time: datetime) -> int:
    """Tính tiền gửi xe theo vé tháng hoặc bảng giá vé lượt."""
    _ = (session, exit_time)
    return 0


def complete_exit_session(session_id: int, exit_img_path: str, fee: int, mode: str) -> dict[str, Any]:
    """Hoàn tất phiên gửi xe khi xe ra bãi và giải phóng chỗ trống."""
    raise NotImplementedError("TODO(TV4): Cài đặt complete_exit_session()")


def get_dashboard_stats() -> dict[str, Any]:
    """Thống kê số xe đang gửi, chỗ trống, doanh thu và tỷ lệ tự động/bán tự động."""
    return {"active_cars": 0, "active_motorbikes": 0, "today_revenue": 0, "auto_rate": 0.0}


def export_history_csv(date_from: str | None = None, date_to: str | None = None) -> bytes:
    """Xuất lịch sử xe vào/ra ra định dạng CSV (UTF-8 BOM mở chuẩn trên Excel)."""
    _ = (date_from, date_to)
    return "plate_number,vehicle_type,entry_time,exit_time,fee,mode\n".encode("utf-8-sig")


# --- Các hàm CRUD vé tháng, tra cứu & nhật ký phục vụ TV5 (UI) và TV1 (controller) ---

def add_monthly_ticket(plate: str, vehicle_type: str, owner: str, start_date: str, end_date: str) -> int:
    """Thêm mới vé tháng (lưu cả plate_number và plate_key) và trả về ticket_id."""
    _ = (make_plate_key(plate), vehicle_type, owner, start_date, end_date)
    raise NotImplementedError("TODO(TV4): Cài đặt add_monthly_ticket()")


def update_monthly_ticket(ticket_id: int, **fields: Any) -> None:
    """Cập nhật thông tin vé tháng theo ticket_id."""
    _ = (ticket_id, fields)
    raise NotImplementedError("TODO(TV4): Cài đặt update_monthly_ticket()")


def renew_monthly_ticket(ticket_id: int, months: int) -> dict[str, Any]:
    """Gia hạn vé tháng thêm số tháng chỉ định và trả về bản ghi đã cập nhật."""
    _ = (ticket_id, months)
    raise NotImplementedError("TODO(TV4): Cài đặt renew_monthly_ticket()")


def delete_monthly_ticket(ticket_id: int) -> None:
    """Xóa vé tháng theo ticket_id."""
    _ = ticket_id
    raise NotImplementedError("TODO(TV4): Cài đặt delete_monthly_ticket()")


def list_monthly_tickets(active_only: bool = False) -> list[dict[str, Any]]:
    """Liệt kê danh sách vé tháng (tùy chọn lọc chỉ vé còn hạn)."""
    _ = active_only
    return []


def list_active_sessions(keyword: str = "") -> list[dict[str, Any]]:
    """Liệt kê danh sách xe đang gửi trong bãi (hỗ trợ lọc theo keyword biển số)."""
    _ = keyword
    return []


def query_history(
    plate: str | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
    mode: str | None = None,
) -> list[dict[str, Any]]:
    """Tra cứu lịch sử vào/ra có bộ lọc cho Tab 3."""
    _ = (make_plate_key(plate) if plate else None, date_from, date_to, mode)
    return []


def write_log(event_type: str, message: str, plate: str | None = None, user: str = "staff") -> None:
    """Ghi nhật ký đóng/mở barrier, cảnh báo hoặc thao tác sửa tay vào bảng system_logs."""
    _ = (event_type, message, make_plate_key(plate) if plate else None, user)


def get_logs(limit: int = 200) -> list[dict[str, Any]]:
    """Lấy danh sách nhật ký hệ thống mới nhất để hiển thị trên Tab 3."""
    _ = limit
    return []
