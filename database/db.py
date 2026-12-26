"""TV4: Cơ sở dữ liệu SQLite và logic nghiệp vụ bãi đỗ xe."""

from contextlib import closing
from datetime import datetime
from pathlib import Path
import sqlite3
from typing import Any

from config import DB_PATH, DEFAULT_CAPACITY, DEFAULT_PRICING, FUZZY_MAX_DISTANCE
from core.postprocess import make_plate_key


def _get_conn(db_path: Path | str = DB_PATH) -> sqlite3.Connection:
    """Mở kết nối SQLite bật foreign_keys và trả kết quả dạng dict-like (Row)."""
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def init_db(db_path: Path | str = DB_PATH) -> None:
    """Khởi tạo 4 bảng SQLite (parking_sessions, monthly_tickets, pricing_rules, system_logs),
    index tra cứu trên plate_key và chèn sẵn bảng giá + sức chứa mặc định từ config.py.
    """
    path = Path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)

    schema_sql = """
    CREATE TABLE IF NOT EXISTS pricing_rules (
        id              INTEGER PRIMARY KEY AUTOINCREMENT,
        vehicle_type    TEXT NOT NULL UNIQUE CHECK (vehicle_type IN ('car', 'motorbike', 'unknown')),
        billing_mode    TEXT NOT NULL CHECK (billing_mode IN ('per_hour', 'per_turn')),
        unit_price      INTEGER NOT NULL CHECK (unit_price >= 0),
        overnight_price INTEGER NOT NULL CHECK (overnight_price >= 0),
        max_capacity    INTEGER NOT NULL CHECK (max_capacity >= 0),
        updated_at      TEXT NOT NULL
    );

    CREATE TABLE IF NOT EXISTS monthly_tickets (
        id              INTEGER PRIMARY KEY AUTOINCREMENT,
        plate_number    TEXT NOT NULL,
        plate_key       TEXT NOT NULL UNIQUE,
        vehicle_type    TEXT NOT NULL CHECK (vehicle_type IN ('car', 'motorbike', 'unknown')),
        owner           TEXT NOT NULL,
        start_date      TEXT NOT NULL,
        end_date        TEXT NOT NULL,
        is_active       INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
        created_at      TEXT NOT NULL
    );

    CREATE TABLE IF NOT EXISTS parking_sessions (
        id               INTEGER PRIMARY KEY AUTOINCREMENT,
        plate_number     TEXT NOT NULL,
        plate_key        TEXT NOT NULL,
        vehicle_type     TEXT NOT NULL CHECK (vehicle_type IN ('car', 'motorbike', 'unknown')),
        entry_time       TEXT NOT NULL,
        exit_time        TEXT,
        entry_image_path TEXT,
        exit_image_path  TEXT,
        entry_mode       TEXT NOT NULL CHECK (entry_mode IN ('AUTO', 'MANUAL')),
        exit_mode        TEXT CHECK (exit_mode IN ('AUTO', 'MANUAL')),
        ocr_conf         REAL NOT NULL DEFAULT 0.0,
        is_monthly       INTEGER NOT NULL DEFAULT 0 CHECK (is_monthly IN (0, 1)),
        ticket_id        INTEGER,
        fee              INTEGER NOT NULL DEFAULT 0 CHECK (fee >= 0),
        status           TEXT NOT NULL DEFAULT 'IN' CHECK (status IN ('IN', 'OUT')),
        FOREIGN KEY (ticket_id) REFERENCES monthly_tickets(id) ON DELETE SET NULL
    );

    CREATE TABLE IF NOT EXISTS system_logs (
        id          INTEGER PRIMARY KEY AUTOINCREMENT,
        timestamp   TEXT NOT NULL,
        event_type  TEXT NOT NULL,
        plate_key   TEXT,
        message     TEXT NOT NULL,
        user        TEXT NOT NULL DEFAULT 'staff'
    );

    CREATE INDEX IF NOT EXISTS idx_sessions_plate_key ON parking_sessions (plate_key);
    CREATE INDEX IF NOT EXISTS idx_sessions_status ON parking_sessions (status);
    CREATE INDEX IF NOT EXISTS idx_tickets_plate_key ON monthly_tickets (plate_key);
    CREATE INDEX IF NOT EXISTS idx_logs_timestamp ON system_logs (timestamp DESC);
    """

    now_iso = datetime.now().isoformat(timespec="seconds")
    default_rows = [
        (
            "car",
            "per_hour",
            int(DEFAULT_PRICING["car"]["per_hour"]),
            int(DEFAULT_PRICING["car"]["flat_overnight"]),
            int(DEFAULT_CAPACITY["car"]),
            now_iso,
        ),
        (
            "motorbike",
            "per_turn",
            int(DEFAULT_PRICING["motorbike"]["per_turn"]),
            int(DEFAULT_PRICING["motorbike"]["flat_overnight"]),
            int(DEFAULT_CAPACITY["motorbike"]),
            now_iso,
        ),
    ]

    with closing(_get_conn(path)) as conn:
        with conn:
            conn.executescript(schema_sql)
            conn.executemany(
                """
                INSERT OR IGNORE INTO pricing_rules
                    (vehicle_type, billing_mode, unit_price, overnight_price, max_capacity, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                default_rows,
            )


def check_capacity(vehicle_type: str) -> dict[str, Any]:
    """Kiểm tra số chỗ trống còn lại theo loại phương tiện (car / motorbike).

    TODO(TV4 - Tuần 2): Truy vấn thực tế từ pricing_rules và đếm số phiên status='IN'.
    """
    max_cap = DEFAULT_CAPACITY.get(vehicle_type, 50)
    return {"available": True, "used": 0, "max_cap": max_cap, "vehicle_type": vehicle_type}


def get_monthly_ticket(plate_number: str) -> dict[str, Any] | None:
    """Tra cứu vé tháng còn hiệu lực theo plate_key.

    TODO(TV4 - Tuần 2): Truy vấn bảng monthly_tickets với plate_key và end_date >= hôm nay.
    """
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
    """Tạo phiên gửi xe mới khi xe vào bãi (lưu cả plate_number và plate_key) và trả về session_id.

    TODO(TV4 - Tuần 2): Cài đặt INSERT vào bảng parking_sessions.
    """
    _ = make_plate_key(plate)
    raise NotImplementedError("TODO(TV4 - Tuần 2): Cài đặt create_entry_session()")


def find_active_session(plate: str, fuzzy: bool = True) -> dict[str, Any] | None:
    """Tìm phiên gửi xe đang ở trong bãi trên plate_key (trả về exact_match=True/False).

    TODO(TV4 - Tuần 2): Ưu tiên khớp chính xác, sau đó fallback Levenshtein <= FUZZY_MAX_DISTANCE.
    """
    _ = (make_plate_key(plate), fuzzy)
    return None


def find_candidate_sessions(plate: str, max_dist: int = FUZZY_MAX_DISTANCE) -> list[dict[str, Any]]:
    """Trả về danh sách ứng viên phiên đang gửi có khoảng cách Levenshtein <= max_dist trên plate_key.

    TODO(TV4 - Tuần 2): Cài đặt tìm kiếm gần đúng phục vụ chế độ Bán tự động.
    """
    _ = (make_plate_key(plate), max_dist)
    return []


def calculate_fee(session: dict[str, Any], exit_time: datetime) -> int:
    """Tính tiền gửi xe theo vé tháng hoặc bảng giá vé lượt.

    TODO(TV4 - Tuần 2): Cài đặt công thức tính phí từ pricing_rules.
    """
    _ = (session, exit_time)
    return 0


def complete_exit_session(session_id: int, exit_img_path: str, fee: int, mode: str) -> dict[str, Any]:
    """Hoàn tất phiên gửi xe khi xe ra bãi và giải phóng chỗ trống.

    TODO(TV4 - Tuần 2): Cài đặt UPDATE status='OUT', exit_time, exit_image_path, fee, exit_mode.
    """
    raise NotImplementedError("TODO(TV4 - Tuần 2): Cài đặt complete_exit_session()")


def get_dashboard_stats() -> dict[str, Any]:
    """Thống kê số xe đang gửi, chỗ trống, doanh thu và tỷ lệ tự động/bán tự động.

    TODO(TV4 - Tuần 2): Cài đặt truy vấn tổng hợp từ parking_sessions.
    """
    return {"active_cars": 0, "active_motorbikes": 0, "today_revenue": 0, "auto_rate": 0.0}


def export_history_csv(date_from: str | None = None, date_to: str | None = None) -> bytes:
    """Xuất lịch sử xe vào/ra ra định dạng CSV (UTF-8 BOM mở chuẩn trên Excel).

    TODO(TV4 - Tuần 2): Truy vấn query_history() và xuất bytes CSV chuẩn UTF-8 BOM.
    """
    _ = (date_from, date_to)
    return "plate_number,vehicle_type,entry_time,exit_time,fee,mode\n".encode("utf-8-sig")


# --- Các hàm CRUD vé tháng, tra cứu & nhật ký phục vụ TV5 (UI) và TV1 (controller) ---

def add_monthly_ticket(plate: str, vehicle_type: str, owner: str, start_date: str, end_date: str) -> int:
    """Thêm mới vé tháng (lưu cả plate_number và plate_key) và trả về ticket_id.

    TODO(TV4 - Tuần 2): Cài đặt INSERT vào bảng monthly_tickets.
    """
    _ = (make_plate_key(plate), vehicle_type, owner, start_date, end_date)
    raise NotImplementedError("TODO(TV4 - Tuần 2): Cài đặt add_monthly_ticket()")


def update_monthly_ticket(ticket_id: int, **fields: Any) -> None:
    """Cập nhật thông tin vé tháng theo ticket_id.

    TODO(TV4 - Tuần 2): Cài đặt UPDATE bảng monthly_tickets.
    """
    _ = (ticket_id, fields)
    raise NotImplementedError("TODO(TV4 - Tuần 2): Cài đặt update_monthly_ticket()")


def renew_monthly_ticket(ticket_id: int, months: int) -> dict[str, Any]:
    """Gia hạn vé tháng thêm số tháng chỉ định và trả về bản ghi đã cập nhật.

    TODO(TV4 - Tuần 2): Cài đặt cộng tháng cho end_date trong monthly_tickets.
    """
    _ = (ticket_id, months)
    raise NotImplementedError("TODO(TV4 - Tuần 2): Cài đặt renew_monthly_ticket()")


def delete_monthly_ticket(ticket_id: int) -> None:
    """Xóa vé tháng theo ticket_id.

    TODO(TV4 - Tuần 2): Cài đặt DELETE bảng monthly_tickets.
    """
    _ = ticket_id
    raise NotImplementedError("TODO(TV4 - Tuần 2): Cài đặt delete_monthly_ticket()")


def list_monthly_tickets(active_only: bool = False) -> list[dict[str, Any]]:
    """Liệt kê danh sách vé tháng (tùy chọn lọc chỉ vé còn hạn).

    TODO(TV4 - Tuần 2): Cài đặt SELECT từ monthly_tickets.
    """
    _ = active_only
    return []


def list_active_sessions(keyword: str = "") -> list[dict[str, Any]]:
    """Liệt kê danh sách xe đang gửi trong bãi (hỗ trợ lọc theo keyword biển số).

    TODO(TV4 - Tuần 2): Cài đặt SELECT status='IN' từ parking_sessions.
    """
    _ = keyword
    return []


def query_history(
    plate: str | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
    mode: str | None = None,
) -> list[dict[str, Any]]:
    """Tra cứu lịch sử vào/ra có bộ lọc cho Tab 3.

    TODO(TV4 - Tuần 2): Cài đặt SELECT lọc theo plate_key, ngày và chế độ.
    """
    _ = (make_plate_key(plate) if plate else None, date_from, date_to, mode)
    return []


def write_log(event_type: str, message: str, plate: str | None = None, user: str = "staff") -> None:
    """Ghi nhật ký đóng/mở barrier, cảnh báo hoặc thao tác sửa tay vào bảng system_logs.

    TODO(TV4 - Tuần 2): Cài đặt INSERT vào system_logs.
    """
    _ = (event_type, message, make_plate_key(plate) if plate else None, user)


def get_logs(limit: int = 200) -> list[dict[str, Any]]:
    """Lấy danh sách nhật ký hệ thống mới nhất để hiển thị trên Tab 3.

    TODO(TV4 - Tuần 2): Cài đặt SELECT ORDER BY timestamp DESC LIMIT ?.
    """
    _ = limit
    return []
