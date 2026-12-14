"""TV4: Cơ sở dữ liệu SQLite và logic nghiệp vụ bãi đỗ xe."""

from datetime import datetime
from pathlib import Path
from typing import Any


DB_PATH = Path(__file__).resolve().parent.parent / "parking.db"


def init_db() -> None:
    """Khởi tạo 4 bảng SQLite (parking_sessions, monthly_tickets, pricing_rules, system_logs).

    TODO(TV4): Cài đặt schema SQLite và dữ liệu bảng giá mặc định.
    """
    raise NotImplementedError("TODO(TV4): Cài đặt init_db()")


def check_capacity(vehicle_type: str) -> dict[str, Any]:
    """Kiểm tra số chỗ trống còn lại theo loại phương tiện (car / motorbike)."""
    return {"available": True, "used": 0, "max_cap": 50, "vehicle_type": vehicle_type}


def get_monthly_ticket(plate_number: str) -> dict[str, Any] | None:
    """Tra cứu vé tháng còn hiệu lực theo biển số."""
    return None


def create_entry_session(
    plate: str,
    vehicle_type: str,
    img_path: str,
    mode: str,
    conf: float,
    is_monthly: bool = False,
) -> int:
    """Tạo phiên gửi xe mới khi xe vào bãi và trả về session_id."""
    raise NotImplementedError("TODO(TV4): Cài đặt create_entry_session()")


def find_active_session(plate: str, fuzzy: bool = True) -> dict[str, Any] | None:
    """Tìm phiên gửi xe đang ở trong bãi (hỗ trợ gợi ý gần đúng nếu lệch 1 ký tự)."""
    return None


def calculate_fee(session: dict[str, Any], exit_time: datetime) -> int:
    """Tính tiền gửi xe theo vé tháng hoặc bảng giá vé lượt."""
    return 0


def complete_exit_session(session_id: int, exit_img_path: str, fee: int, mode: str) -> dict[str, Any]:
    """Hoàn tất phiên gửi xe khi xe ra bãi và giải phóng chỗ trống."""
    raise NotImplementedError("TODO(TV4): Cài đặt complete_exit_session()")


def get_dashboard_stats() -> dict[str, Any]:
    """Thống kê số xe đang gửi, chỗ trống, doanh thu và tỷ lệ tự động/bán tự động."""
    return {"active_cars": 0, "active_motorbikes": 0, "today_revenue": 0, "auto_rate": 0.0}


def export_history_csv(date_from: str | None = None, date_to: str | None = None) -> bytes:
    """Xuất lịch sử xe vào/ra ra định dạng CSV (UTF-8 BOM)."""
    return "plate_number,vehicle_type,entry_time,exit_time,fee,mode\n".encode("utf-8-sig")
