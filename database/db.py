"""TV4: Cơ sở dữ liệu SQLite và logic nghiệp vụ bãi đỗ xe."""

import calendar
from contextlib import closing
import csv
from datetime import date, datetime
import io
import math
from pathlib import Path
import sqlite3
from typing import Any

from config import DB_PATH, DEFAULT_CAPACITY, DEFAULT_PRICING, FUZZY_MAX_DISTANCE
from core.postprocess import make_plate_key

_VALID_VEHICLE_TYPES = {"car", "motorbike"}
_VALID_MODES = {"AUTO", "MANUAL"}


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


def _normalize_vehicle_type(vehicle_type: str) -> str:
    """Chỉ chấp nhận ô tô ('car') hoặc xe máy ('motorbike') trong nghiệp vụ bãi đỗ."""
    vtype = (vehicle_type or "").strip().lower()
    if vtype not in _VALID_VEHICLE_TYPES:
        raise ValueError(
            f"Loại xe không hợp lệ: {vehicle_type!r}. Chỉ chấp nhận 'car' hoặc 'motorbike'."
        )
    return vtype


def _levenshtein(a: str, b: str, max_dist: int = FUZZY_MAX_DISTANCE) -> int:
    """Tính khoảng cách Levenshtein có cắt sớm (bộ nhớ O(min(m, n)))."""
    if a == b:
        return 0
    if max_dist < 0:
        return 1
    if abs(len(a) - len(b)) > max_dist:
        return max_dist + 1
    if len(a) > len(b):
        a, b = b, a

    prev = list(range(len(a) + 1))
    for i, ch_b in enumerate(b, start=1):
        curr = [i]
        row_min = i
        for j, ch_a in enumerate(a, start=1):
            cost = 0 if ch_a == ch_b else 1
            val = min(curr[j - 1] + 1, prev[j] + 1, prev[j - 1] + cost)
            curr.append(val)
            if val < row_min:
                row_min = val
        if row_min > max_dist:
            return max_dist + 1
        prev = curr
    return prev[-1]


def check_capacity(vehicle_type: str) -> dict[str, Any]:
    """Kiểm tra số chỗ trống còn lại theo loại phương tiện (car / motorbike)."""
    vtype = _normalize_vehicle_type(vehicle_type)
    with closing(_get_conn(DB_PATH)) as conn:
        rule = conn.execute(
            "SELECT max_capacity FROM pricing_rules WHERE vehicle_type = ?",
            (vtype,),
        ).fetchone()
        max_cap = int(rule["max_capacity"]) if rule else int(DEFAULT_CAPACITY[vtype])
        used = int(
            conn.execute(
                "SELECT COUNT(*) FROM parking_sessions WHERE status = 'IN' AND vehicle_type = ?",
                (vtype,),
            ).fetchone()[0]
        )
    return {"available": used < max_cap, "used": used, "max_cap": max_cap, "vehicle_type": vtype}


def get_monthly_ticket(plate_number: str) -> dict[str, Any] | None:
    """Tra cứu vé tháng còn hiệu lực theo plate_key."""
    plate_key = make_plate_key(plate_number)
    if not plate_key:
        return None
    today_str = date.today().isoformat()
    with closing(_get_conn(DB_PATH)) as conn:
        row = conn.execute(
            """
            SELECT * FROM monthly_tickets
            WHERE plate_key = ?
              AND vehicle_type IN ('car', 'motorbike')
              AND is_active = 1
              AND start_date <= ?
              AND end_date >= ?
            LIMIT 1
            """,
            (plate_key, today_str, today_str),
        ).fetchone()
    return dict(row) if row else None


def create_entry_session(
    plate: str,
    vehicle_type: str,
    img_path: str,
    mode: str,
    conf: float,
    is_monthly: bool = False,
) -> int:
    """Tạo phiên gửi xe mới khi xe vào bãi (lưu cả plate_number và plate_key) và trả về session_id."""
    plate_number = (plate or "").strip().upper()
    plate_key = make_plate_key(plate_number)
    if not plate_key:
        raise ValueError("Biển số xe không hợp lệ.")

    vtype = _normalize_vehicle_type(vehicle_type)
    entry_mode = (mode or "AUTO").strip().upper()
    if entry_mode not in _VALID_MODES:
        raise ValueError(f"Chế độ không hợp lệ: {mode!r}. Chỉ chấp nhận 'AUTO' hoặc 'MANUAL'.")
    today_str = date.today().isoformat()

    with closing(_get_conn(DB_PATH)) as conn:
        with conn:
            dup = conn.execute(
                """
                SELECT id, plate_number FROM parking_sessions
                WHERE plate_key = ? AND status = 'IN'
                  AND vehicle_type IN ('car', 'motorbike')
                LIMIT 1
                """,
                (plate_key,),
            ).fetchone()
            if dup:
                raise ValueError(
                    f"Xe {dup['plate_number']} đã có phiên đang gửi trong bãi (ID={dup['id']})."
                )

            rule = conn.execute(
                "SELECT max_capacity FROM pricing_rules WHERE vehicle_type = ?",
                (vtype,),
            ).fetchone()
            max_cap = int(rule["max_capacity"]) if rule else int(DEFAULT_CAPACITY[vtype])
            used = int(
                conn.execute(
                    "SELECT COUNT(*) FROM parking_sessions WHERE status = 'IN' AND vehicle_type = ?",
                    (vtype,),
                ).fetchone()[0]
            )
            if used >= max_cap:
                raise ValueError(f"Bãi đỗ đã hết chỗ cho loại xe '{vtype}' ({used}/{max_cap}).")

            ticket_id = None
            if is_monthly:
                trow = conn.execute(
                    """
                    SELECT id FROM monthly_tickets
                    WHERE plate_key = ?
                      AND vehicle_type = ?
                      AND is_active = 1
                      AND start_date <= ?
                      AND end_date >= ?
                    LIMIT 1
                    """,
                    (plate_key, vtype, today_str, today_str),
                ).fetchone()
                if not trow:
                    raise ValueError(
                        f"Không tìm thấy vé tháng còn hiệu lực cho xe {plate_number} ({vtype})."
                    )
                ticket_id = int(trow["id"])

            cur = conn.execute(
                """
                INSERT INTO parking_sessions (
                    plate_number, plate_key, vehicle_type, entry_time,
                    entry_image_path, entry_mode, ocr_conf,
                    is_monthly, ticket_id, fee, status
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 0, 'IN')
                """,
                (
                    plate_number,
                    plate_key,
                    vtype,
                    datetime.now().isoformat(timespec="seconds"),
                    img_path or "",
                    entry_mode,
                    float(conf or 0.0),
                    1 if is_monthly else 0,
                    ticket_id,
                ),
            )
            return int(cur.lastrowid)


def find_candidate_sessions(plate: str, max_dist: int = FUZZY_MAX_DISTANCE) -> list[dict[str, Any]]:
    """Trả về danh sách ứng viên phiên đang gửi có khoảng cách Levenshtein <= max_dist trên plate_key."""
    plate_key = make_plate_key(plate)
    if not plate_key or max_dist < 0:
        return []

    with closing(_get_conn(DB_PATH)) as conn:
        rows = conn.execute(
            """
            SELECT * FROM parking_sessions
            WHERE status = 'IN'
            ORDER BY entry_time DESC, id DESC
            """
        ).fetchall()

    candidates: list[dict[str, Any]] = []
    for row in rows:
        dist = _levenshtein(plate_key, row["plate_key"], max_dist=max_dist)
        if dist <= max_dist:
            candidates.append({**dict(row), "distance": dist, "exact_match": dist == 0})

    candidates.sort(key=lambda item: (item["distance"], -item["id"]))
    return candidates


def find_active_session(plate: str, fuzzy: bool = True) -> dict[str, Any] | None:
    """Tìm phiên gửi xe đang ở trong bãi trên plate_key (ưu tiên khớp chính xác, fallback Levenshtein)."""
    plate_key = make_plate_key(plate)
    if not plate_key:
        return None

    with closing(_get_conn(DB_PATH)) as conn:
        exact = conn.execute(
            """
            SELECT * FROM parking_sessions
            WHERE status = 'IN'
              AND plate_key = ?
            ORDER BY id DESC LIMIT 1
            """,
            (plate_key,),
        ).fetchone()
        if exact:
            return {**dict(exact), "exact_match": True, "distance": 0}

    if not fuzzy:
        return None

    candidates = find_candidate_sessions(plate_key, max_dist=FUZZY_MAX_DISTANCE)
    return candidates[0] if candidates else None


def calculate_fee(session: dict[str, Any], exit_time: datetime) -> int:
    """Tính tiền gửi xe theo vé tháng hoặc bảng giá vé lượt."""
    vtype = _normalize_vehicle_type(session["vehicle_type"])
    if session.get("is_monthly"):
        return 0

    entry_raw = session["entry_time"]
    entry_dt = entry_raw if isinstance(entry_raw, datetime) else datetime.fromisoformat(str(entry_raw).strip())
    exit_dt = exit_time if isinstance(exit_time, datetime) else datetime.fromisoformat(str(exit_time).strip())
    if exit_dt < entry_dt:
        raise ValueError("Giờ ra không được nhỏ hơn giờ vào.")

    with closing(_get_conn(DB_PATH)) as conn:
        rule = conn.execute(
            "SELECT billing_mode, unit_price, overnight_price FROM pricing_rules WHERE vehicle_type = ?",
            (vtype,),
        ).fetchone()
    if not rule:
        raise ValueError(f"Chưa cấu hình bảng giá cho loại xe: {vtype!r}")

    unit_price = int(rule["unit_price"])
    overnight_price = int(rule["overnight_price"])
    total_seconds = (exit_dt - entry_dt).total_seconds()
    nights = max(0, (exit_dt.date() - entry_dt.date()).days)

    if rule["billing_mode"] == "per_hour":
        if nights == 0 or overnight_price == 0:
            billable_hours = 1 if total_seconds <= 0 else math.ceil(total_seconds / 3600)
            return billable_hours * unit_price
        extra_seconds = max(0.0, total_seconds - nights * 86400)
        extra_hours = math.ceil(extra_seconds / 3600) if extra_seconds > 0 else 0
        return nights * overnight_price + extra_hours * unit_price

    if nights == 0:
        return unit_price
    if overnight_price == 0:
        return (nights + 1) * unit_price
    extra_seconds = max(0.0, total_seconds - nights * 86400)
    return nights * overnight_price + (unit_price if extra_seconds > 0 else 0)


def complete_exit_session(session_id: int, exit_img_path: str, fee: int, mode: str) -> dict[str, Any]:
    """Hoàn tất phiên gửi xe khi xe ra bãi và giải phóng chỗ trống."""
    if isinstance(fee, bool) or int(fee) < 0:
        raise ValueError("Phí gửi xe không hợp lệ hoặc âm.")
    fee_val = int(fee)
    exit_mode = (mode or "AUTO").strip().upper()
    if exit_mode not in _VALID_MODES:
        raise ValueError(f"Chế độ không hợp lệ: {mode!r}. Chỉ chấp nhận 'AUTO' hoặc 'MANUAL'.")

    with closing(_get_conn(DB_PATH)) as conn:
        with conn:
            row = conn.execute(
                "SELECT * FROM parking_sessions WHERE id = ?",
                (int(session_id),),
            ).fetchone()
            if not row:
                raise ValueError(f"Không tìm thấy phiên gửi xe ID={session_id}.")
            if row["vehicle_type"] not in _VALID_VEHICLE_TYPES:
                raise ValueError(
                    f"Phiên gửi xe ID={session_id} có loại xe không hợp lệ ({row['vehicle_type']!r})."
                )
            if row["status"] != "IN":
                raise ValueError(f"Phiên gửi xe ID={session_id} đã hoàn tất trước đó.")

            conn.execute(
                """
                UPDATE parking_sessions
                SET status = 'OUT', exit_time = ?, exit_image_path = ?, fee = ?, exit_mode = ?
                WHERE id = ?
                """,
                (
                    datetime.now().isoformat(timespec="seconds"),
                    exit_img_path or "",
                    fee_val,
                    exit_mode,
                    int(session_id),
                ),
            )
            updated = conn.execute(
                "SELECT * FROM parking_sessions WHERE id = ?",
                (int(session_id),),
            ).fetchone()
            return dict(updated)


def get_dashboard_stats() -> dict[str, Any]:
    """Thống kê số xe đang gửi, chỗ trống, doanh thu và tỷ lệ tự động/bán tự động."""
    today_str = date.today().isoformat()
    with closing(_get_conn(DB_PATH)) as conn:
        cap_rows = {
            r["vehicle_type"]: int(r["max_capacity"])
            for r in conn.execute(
                "SELECT vehicle_type, max_capacity FROM pricing_rules "
                "WHERE vehicle_type IN ('car', 'motorbike')"
            ).fetchall()
        }
        summary = conn.execute(
            """
            SELECT
                COALESCE(SUM(CASE WHEN status = 'IN' AND vehicle_type = 'car' THEN 1 ELSE 0 END), 0) AS active_cars,
                COALESCE(SUM(CASE WHEN status = 'IN' AND vehicle_type = 'motorbike' THEN 1 ELSE 0 END), 0) AS active_motorbikes,
                COALESCE(SUM(CASE WHEN status = 'OUT' THEN fee ELSE 0 END), 0) AS total_revenue,
                COALESCE(SUM(CASE WHEN status = 'OUT' AND substr(exit_time, 1, 10) = ? THEN fee ELSE 0 END), 0) AS today_revenue,
                COUNT(*) AS total_sessions,
                COALESCE(SUM(CASE WHEN entry_mode = 'MANUAL' OR exit_mode = 'MANUAL' THEN 1 ELSE 0 END), 0) AS manual_count
            FROM parking_sessions
            WHERE vehicle_type IN ('car', 'motorbike')
            """,
            (today_str,),
        ).fetchone()

    active_cars = int(summary["active_cars"])
    active_motorbikes = int(summary["active_motorbikes"])
    max_car = cap_rows.get("car", int(DEFAULT_CAPACITY["car"]))
    max_bike = cap_rows.get("motorbike", int(DEFAULT_CAPACITY["motorbike"]))
    total_sessions = int(summary["total_sessions"])
    manual_count = int(summary["manual_count"])
    auto_rate = round(((total_sessions - manual_count) / total_sessions) * 100, 1) if total_sessions else 0.0
    manual_rate = round(100.0 - auto_rate, 1) if total_sessions else 0.0

    return {
        "active_cars": active_cars,
        "active_motorbikes": active_motorbikes,
        "available_cars": max(0, max_car - active_cars),
        "available_motorbikes": max(0, max_bike - active_motorbikes),
        "today_revenue": int(summary["today_revenue"]),
        "total_revenue": int(summary["total_revenue"]),
        "auto_rate": auto_rate,
        "manual_rate": manual_rate,
    }


def export_history_csv(date_from: str | None = None, date_to: str | None = None) -> bytes:
    """Xuất lịch sử xe vào/ra ra định dạng CSV (UTF-8 BOM mở chuẩn trên Excel)."""
    records = query_history(date_from=date_from, date_to=date_to)
    buf = io.StringIO(newline="")
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(["plate_number", "vehicle_type", "entry_time", "exit_time", "fee", "mode"])
    for row in records:
        mode = "MANUAL" if (row["entry_mode"] == "MANUAL" or row.get("exit_mode") == "MANUAL") else row["entry_mode"]
        writer.writerow(
            [
                row["plate_number"],
                row["vehicle_type"],
                row["entry_time"],
                row.get("exit_time") or "",
                row["fee"],
                mode,
            ]
        )
    return buf.getvalue().encode("utf-8-sig")


# --- CRUD vé tháng, tra cứu & nhật ký ---


def add_monthly_ticket(plate: str, vehicle_type: str, owner: str, start_date: str, end_date: str) -> int:
    """Thêm mới vé tháng (lưu cả plate_number và plate_key) và trả về ticket_id."""
    plate_number = (plate or "").strip().upper()
    plate_key = make_plate_key(plate_number)
    if not plate_key:
        raise ValueError("Biển số xe không hợp lệ.")

    vtype = _normalize_vehicle_type(vehicle_type)
    owner_name = (owner or "").strip()
    if not owner_name:
        raise ValueError("Tên chủ xe không được để trống.")

    start_d = date.fromisoformat(str(start_date).strip()[:10])
    end_d = date.fromisoformat(str(end_date).strip()[:10])
    if end_d < start_d:
        raise ValueError("Ngày hết hạn phải lớn hơn hoặc bằng ngày bắt đầu.")

    with closing(_get_conn(DB_PATH)) as conn:
        with conn:
            try:
                cur = conn.execute(
                    """
                    INSERT INTO monthly_tickets (
                        plate_number, plate_key, vehicle_type, owner,
                        start_date, end_date, is_active, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, 1, ?)
                    """,
                    (
                        plate_number,
                        plate_key,
                        vtype,
                        owner_name,
                        start_d.isoformat(),
                        end_d.isoformat(),
                        datetime.now().isoformat(timespec="seconds"),
                    ),
                )
            except sqlite3.IntegrityError as exc:
                raise ValueError(f"Biển số {plate_number} đã tồn tại vé tháng.") from exc
            return int(cur.lastrowid)


def update_monthly_ticket(ticket_id: int, **fields: Any) -> None:
    """Cập nhật thông tin vé tháng theo ticket_id (bao gồm cả gia hạn end_date / is_active)."""
    if not fields:
        return

    allowed = {"plate_number", "vehicle_type", "owner", "start_date", "end_date", "is_active"}
    with closing(_get_conn(DB_PATH)) as conn:
        with conn:
            current = conn.execute(
                "SELECT * FROM monthly_tickets WHERE id = ?",
                (int(ticket_id),),
            ).fetchone()
            if not current:
                raise ValueError(f"Không tìm thấy vé tháng ID={ticket_id}.")

            updates: dict[str, Any] = {}
            for raw_key, val in fields.items():
                key = "plate_number" if raw_key == "plate" else raw_key
                if key not in allowed:
                    raise ValueError(f"Không hỗ trợ cập nhật trường: {raw_key!r}")
                if key == "plate_number":
                    pnum = str(val).strip().upper()
                    pkey = make_plate_key(pnum)
                    if not pkey:
                        raise ValueError("Biển số cập nhật không hợp lệ.")
                    updates["plate_number"] = pnum
                    updates["plate_key"] = pkey
                elif key == "vehicle_type":
                    updates["vehicle_type"] = _normalize_vehicle_type(str(val))
                elif key == "owner":
                    owner_val = str(val).strip()
                    if not owner_val:
                        raise ValueError("Tên chủ xe không được để trống.")
                    updates["owner"] = owner_val
                elif key in {"start_date", "end_date"}:
                    updates[key] = date.fromisoformat(str(val).strip()[:10]).isoformat()
                elif key == "is_active":
                    if not isinstance(val, int) or val not in (0, 1):
                        raise ValueError(f"Giá trị is_active không hợp lệ: {val!r}")
                    updates["is_active"] = int(val)

            final_start = date.fromisoformat(updates.get("start_date", current["start_date"])[:10])
            final_end = date.fromisoformat(updates.get("end_date", current["end_date"])[:10])
            if final_end < final_start:
                raise ValueError("Ngày hết hạn phải lớn hơn hoặc bằng ngày bắt đầu.")

            set_clause = ", ".join(f"{col} = ?" for col in updates)
            params = list(updates.values()) + [int(ticket_id)]
            try:
                conn.execute(f"UPDATE monthly_tickets SET {set_clause} WHERE id = ?", params)
            except sqlite3.IntegrityError as exc:
                raise ValueError("Biển số cập nhật bị trùng với vé tháng khác.") from exc


def renew_monthly_ticket(ticket_id: int, months: int) -> dict[str, Any]:
    """Gia hạn vé tháng thêm số tháng chỉ định và trả về bản ghi đã cập nhật."""
    if isinstance(months, bool) or not isinstance(months, int) or months < 1:
        raise ValueError("Số tháng gia hạn phải là số nguyên >= 1.")

    with closing(_get_conn(DB_PATH)) as conn:
        with conn:
            row = conn.execute(
                "SELECT * FROM monthly_tickets WHERE id = ?",
                (int(ticket_id),),
            ).fetchone()
            if not row:
                raise ValueError(f"Không tìm thấy vé tháng ID={ticket_id}.")

            anchor = max(date.fromisoformat(str(row["end_date"]).strip()[:10]), date.today())
            total_months = (anchor.month - 1) + months
            year = anchor.year + total_months // 12
            month = total_months % 12 + 1
            new_end = date(year, month, min(anchor.day, calendar.monthrange(year, month)[1]))

            conn.execute(
                "UPDATE monthly_tickets SET end_date = ?, is_active = 1 WHERE id = ?",
                (new_end.isoformat(), int(ticket_id)),
            )
            updated = conn.execute(
                "SELECT * FROM monthly_tickets WHERE id = ?",
                (int(ticket_id),),
            ).fetchone()
            return dict(updated)    


def delete_monthly_ticket(ticket_id: int) -> None:
    """Xóa vé tháng theo ticket_id."""
    with closing(_get_conn(DB_PATH)) as conn:
        with conn:
            cur = conn.execute("DELETE FROM monthly_tickets WHERE id = ?", (int(ticket_id),))
            if cur.rowcount == 0:
                raise ValueError(f"Không tìm thấy vé tháng ID={ticket_id}.")


def list_monthly_tickets(active_only: bool = False) -> list[dict[str, Any]]:
    """Liệt kê danh sách vé tháng (tùy chọn lọc chỉ vé còn hạn)."""
    sql = "SELECT * FROM monthly_tickets WHERE vehicle_type IN ('car', 'motorbike')"
    params: list[Any] = []
    if active_only:
        today_str = date.today().isoformat()
        sql += " AND is_active = 1 AND start_date <= ? AND end_date >= ?"
        params.extend([today_str, today_str])
    sql += " ORDER BY end_date DESC, id DESC"

    with closing(_get_conn(DB_PATH)) as conn:
        rows = conn.execute(sql, params).fetchall()
    return [dict(r) for r in rows]


def list_active_sessions(keyword: str = "") -> list[dict[str, Any]]:
    """Liệt kê danh sách xe đang gửi trong bãi (hỗ trợ lọc theo keyword biển số)."""
    kw = (keyword or "").strip()
    sql = (
        "SELECT * FROM parking_sessions "
        "WHERE status = 'IN' AND vehicle_type IN ('car', 'motorbike')"
    )
    params: list[Any] = []
    if kw:
        kw_key = make_plate_key(kw)
        sql += " AND (UPPER(plate_number) LIKE ? OR plate_key LIKE ?)"
        params.extend([f"%{kw.upper()}%", f"%{kw_key or kw.upper()}%"])
    sql += " ORDER BY entry_time DESC, id DESC"

    with closing(_get_conn(DB_PATH)) as conn:
        rows = conn.execute(sql, params).fetchall()
    return [dict(r) for r in rows]


def query_history(
    plate: str | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
    mode: str | None = None,
) -> list[dict[str, Any]]:
    """Tra cứu lịch sử vào/ra có bộ lọc cho Tab 3."""
    conditions: list[str] = ["vehicle_type IN ('car', 'motorbike')"]
    params: list[Any] = []

    if plate:
        pkey = make_plate_key(plate)
        if pkey:
            conditions.append("plate_key LIKE ?")
            params.append(f"%{pkey}%")
        else:
            conditions.append("UPPER(plate_number) LIKE ?")
            params.append(f"%{plate.strip().upper()}%")

    if date_from:
        conditions.append("substr(entry_time, 1, 10) >= ?")
        params.append(date.fromisoformat(str(date_from).strip()[:10]).isoformat())

    if date_to:
        conditions.append("substr(entry_time, 1, 10) <= ?")
        params.append(date.fromisoformat(str(date_to).strip()[:10]).isoformat())

    if mode:
        norm_mode = mode.strip().upper()
        if norm_mode not in _VALID_MODES:
            raise ValueError(f"Chế độ không hợp lệ: {mode!r}. Chỉ chấp nhận 'AUTO' hoặc 'MANUAL'.")
        conditions.append(
            "CASE WHEN entry_mode = 'MANUAL' OR exit_mode = 'MANUAL' "
            "THEN 'MANUAL' ELSE 'AUTO' END = ?"
        )
        params.append(norm_mode)

    sql = f"SELECT * FROM parking_sessions WHERE {' AND '.join(conditions)} ORDER BY entry_time DESC, id DESC"

    with closing(_get_conn(DB_PATH)) as conn:
        rows = conn.execute(sql, params).fetchall()
    return [dict(r) for r in rows]


def write_log(event_type: str, message: str, plate: str | None = None, user: str = "staff") -> None:
    """Ghi nhật ký đóng/mở barrier, cảnh báo hoặc thao tác sửa tay vào bảng system_logs."""
    plate_key = (make_plate_key(plate) or None) if plate else None
    with closing(_get_conn(DB_PATH)) as conn:
        with conn:
            conn.execute(
                """
                INSERT INTO system_logs (timestamp, event_type, plate_key, message, user)
                VALUES (?, ?, ?, ?, ?)
                """,
                (
                    datetime.now().isoformat(timespec="seconds"),
                    (event_type or "INFO").strip().upper(),
                    plate_key,
                    (message or "").strip(),
                    (user or "staff").strip(),
                ),
            )


def get_logs(limit: int = 200) -> list[dict[str, Any]]:
    """Lấy danh sách nhật ký hệ thống mới nhất để hiển thị trên Tab 3."""
    safe_limit = max(1, int(limit))
    with closing(_get_conn(DB_PATH)) as conn:
        rows = conn.execute(
            "SELECT * FROM system_logs ORDER BY timestamp DESC, id DESC LIMIT ?",
            (safe_limit,),
        ).fetchall()
    return [dict(r) for r in rows]