"""TV4: Script kiểm thử Mốc M1 — xác minh init_db() tạo đủ 4 bảng, index và bảng giá mặc định."""

from pathlib import Path
import sqlite3
import tempfile

from database.db import init_db


def test_m1_init_db() -> None:
    with tempfile.TemporaryDirectory() as tmp_dir:
        test_db = Path(tmp_dir) / "test_parking.db"

        # Gọi 2 lần để kiểm tra tính an toàn idempotent (không trùng bảng giá mặc định)
        init_db(test_db)
        init_db(test_db)

        conn = sqlite3.connect(str(test_db))
        try:
            tables = {
                row[0]
                for row in conn.execute(
                    "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
                ).fetchall()
            }
            expected_tables = {"pricing_rules", "monthly_tickets", "parking_sessions", "system_logs"}
            assert tables == expected_tables, f"Thiếu bảng: {expected_tables - tables}"

            indexes = {
                row[0]
                for row in conn.execute(
                    "SELECT name FROM sqlite_master WHERE type='index' AND name LIKE 'idx_%'"
                ).fetchall()
            }
            expected_indexes = {
                "idx_sessions_plate_key",
                "idx_sessions_status",
                "idx_tickets_plate_key",
                "idx_logs_timestamp",
            }
            assert expected_indexes.issubset(indexes), f"Thiếu index: {expected_indexes - indexes}"

            rules = conn.execute(
                "SELECT vehicle_type, billing_mode, unit_price, overnight_price, max_capacity "
                "FROM pricing_rules ORDER BY vehicle_type"
            ).fetchall()
            assert len(rules) == 2, f"Phải có đúng 2 dòng bảng giá mặc định, nhận được: {len(rules)}"

            # Kiểm tra ràng buộc CHECK từ chối vehicle_type sai hợp đồng
            rejected = False
            try:
                conn.execute(
                    "INSERT INTO parking_sessions (plate_number, plate_key, vehicle_type, entry_time, entry_mode) "
                    "VALUES ('30A-123.45', '30A12345', 'truck', '2026-12-22T10:00:00', 'AUTO')"
                )
            except sqlite3.IntegrityError:
                rejected = True
            assert rejected, "Ràng buộc CHECK vehicle_type phải từ chối 'truck'"

            print("PASS M1 DB TEST!")
            print("Tables:", sorted(tables))
            print("Indexes:", sorted(indexes))
            print("Default pricing_rules:", rules)
        finally:
            conn.close()


if __name__ == "__main__":
    test_m1_init_db()
