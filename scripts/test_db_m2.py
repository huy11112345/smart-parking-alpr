from contextlib import closing
import csv
from datetime import date, datetime, timedelta
import io
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from config import DEFAULT_PRICING
from database import db


class TestSmartParkingDB(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.original_db_path = db.DB_PATH
        db.DB_PATH = Path(self.tmp_dir.name) / "test_parking.db"
        db.init_db(db.DB_PATH)

    def tearDown(self) -> None:
        db.DB_PATH = self.original_db_path
        self.tmp_dir.cleanup()

    def test_init_db_creates_4_tables_and_two_vehicle_rules(self) -> None:
        with closing(sqlite3.connect(str(db.DB_PATH))) as conn:
            tables = {
                row[0]
                for row in conn.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'"
                ).fetchall()
            }
            rule_types = {
                row[0]
                for row in conn.execute("SELECT vehicle_type FROM pricing_rules").fetchall()
            }

        for expected in {"parking_sessions", "monthly_tickets", "pricing_rules", "system_logs"}:
            self.assertIn(expected, tables)
        self.assertEqual(rule_types, {"car", "motorbike"})

    def test_reject_unknown_and_filter_legacy_rows(self) -> None:
        today = date.today()
        with self.assertRaises(ValueError):
            db.check_capacity("unknown")
        with self.assertRaises(ValueError):
            db.create_entry_session("51F-000.01", "unknown", "in.jpg", "AUTO", 0.5, False)
        with self.assertRaises(ValueError):
            db.add_monthly_ticket(
                "51F-000.01", "unknown", "Khách",
                today.isoformat(), (today + timedelta(days=30)).isoformat(),
            )
        for is_monthly in (0, 1):
            with self.assertRaises(ValueError):
                db.calculate_fee(
                    {"vehicle_type": "unknown", "entry_time": "2026-12-26T08:00:00", "is_monthly": is_monthly},
                    datetime(2026, 12, 26, 10, 0, 0),
                )

        tid = db.add_monthly_ticket(
            "30A-000.02", "car", "Nguyễn Văn X",
            today.isoformat(), (today + timedelta(days=30)).isoformat(),
        )
        with self.assertRaises(ValueError):
            db.update_monthly_ticket(tid, vehicle_type="unknown")

        with closing(db._get_conn(db.DB_PATH)) as conn:
            with conn:
                conn.execute(
                    """
                    INSERT INTO parking_sessions (
                        plate_number, plate_key, vehicle_type, entry_time,
                        entry_mode, ocr_conf, is_monthly, fee, status
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    ("99Z-999.99", "99Z99999", "unknown", "2026-12-26T08:00:00", "AUTO", 0.5, 0, 0, "IN"),
                )

        self.assertEqual(db.list_active_sessions(), [])
        self.assertEqual(db.query_history(), [])
        legacy = db.find_active_session("99Z-999.99", fuzzy=True)
        self.assertIsNotNone(legacy)
        self.assertEqual(legacy["vehicle_type"], "unknown")
        self.assertTrue(legacy["exact_match"])
        stats = db.get_dashboard_stats()
        self.assertEqual(stats["active_cars"], 0)
        self.assertEqual(stats["active_motorbikes"], 0)

    def test_monthly_ticket_crud_and_renew_via_update(self) -> None:
        today = date.today()
        tid = db.add_monthly_ticket(
            "29B1-123.45", "motorbike", "Nguyễn Văn A",
            (today - timedelta(days=5)).isoformat(),
            (today + timedelta(days=10)).isoformat(),
        )
        self.assertEqual(db.get_monthly_ticket("29b1 12345")["id"], tid)

        # Chặn trùng plate_key UNIQUE
        with self.assertRaises(ValueError):
            db.add_monthly_ticket(
                "29B112345", "motorbike", "Người trùng",
                today.isoformat(), (today + timedelta(days=30)).isoformat(),
            )

        # Sửa chủ xe & biển số
        db.update_monthly_ticket(tid, owner="Trần Văn B", plate_number="29B1-999.99")
        self.assertEqual(db.get_monthly_ticket("29B199999")["owner"], "Trần Văn B")
        self.assertIsNone(db.get_monthly_ticket("29B112345"))

        # Vé hết hạn không nằm trong active_only
        expired_id = db.add_monthly_ticket(
            "51G-111.11", "car", "Lê Thị C",
            (today - timedelta(days=40)).isoformat(),
            (today - timedelta(days=10)).isoformat(),
        )
        self.assertIsNone(db.get_monthly_ticket("51G11111"))
        self.assertEqual(len(db.list_monthly_tickets(active_only=True)), 1)
        self.assertEqual(len(db.list_monthly_tickets(active_only=False)), 2)

        # Gia hạn vé bằng update_monthly_ticket
        db.update_monthly_ticket(
            expired_id,
            end_date=(today + timedelta(days=30)).isoformat(),
            is_active=1,
        )
        self.assertIsNotNone(db.get_monthly_ticket("51G11111"))

        # Khóa tạm & xóa vé
        db.update_monthly_ticket(expired_id, is_active=0)
        self.assertIsNone(db.get_monthly_ticket("51G11111"))
        db.delete_monthly_ticket(expired_id)
        self.assertEqual(len(db.list_monthly_tickets(active_only=False)), 1)

    def test_entry_monthly_validation_duplicate_and_capacity(self) -> None:
        today = date.today()
        with closing(db._get_conn(db.DB_PATH)) as conn:
            with conn:
                conn.execute("UPDATE pricing_rules SET max_capacity = 2 WHERE vehicle_type = 'car'")
                conn.execute("UPDATE pricing_rules SET max_capacity = 3 WHERE vehicle_type = 'motorbike'")

        # Bắt buộc phải có vé tháng còn hạn đúng loại xe khi is_monthly=True
        with self.assertRaises(ValueError):
            db.create_entry_session("30A-123.45", "car", "in1.jpg", "AUTO", 0.96, True)

        tid = db.add_monthly_ticket(
            "30A-123.45", "car", "Phạm D",
            today.isoformat(), (today + timedelta(days=30)).isoformat(),
        )
        sid = db.create_entry_session("30A-123.45", "car", "in1.jpg", "AUTO", 0.96, True)
        self.assertEqual(db.find_active_session("30A-123.45")["ticket_id"], tid)
        self.assertIsInstance(sid, int)

        # Chặn trùng biển đang IN
        with self.assertRaises(ValueError):
            db.create_entry_session("30a 12345", "car", "in_dup.jpg", "AUTO", 0.95, False)

        # Đầy bãi ô tô (max=2) nhưng xe máy vẫn còn chỗ
        db.create_entry_session("30A-678.90", "car", "in2.jpg", "AUTO", 0.94, False)
        cap_car = db.check_capacity("car")
        self.assertFalse(cap_car["available"])
        self.assertEqual(cap_car["used"], 2)
        self.assertEqual(cap_car["max_cap"], 2)

        with self.assertRaises(ValueError):
            db.create_entry_session("30A-999.99", "car", "in3.jpg", "AUTO", 0.92, False)

        self.assertTrue(db.check_capacity("motorbike")["available"])

    def test_fuzzy_levenshtein_le_2(self) -> None:
        sid = db.create_entry_session("29B1-123.45", "motorbike", "entry_a.jpg", "AUTO", 0.91, False)

        exact = db.find_active_session("29b1 12345")
        self.assertEqual(exact["id"], sid)
        self.assertTrue(exact["exact_match"])
        self.assertEqual(exact["distance"], 0)

        with patch.object(db, "FUZZY_MAX_DISTANCE", 2):
            f1 = db.find_active_session("29B1-128.45", fuzzy=True)
            self.assertEqual(f1["distance"], 1)
            self.assertFalse(f1["exact_match"])

            f2 = db.find_active_session("2981-128.45", fuzzy=True)
            self.assertEqual(f2["distance"], 2)
            self.assertFalse(f2["exact_match"])

            self.assertIsNone(db.find_active_session("2981-128.46", fuzzy=True))
            self.assertIsNone(db.find_active_session("29B1-128.45", fuzzy=False))

    def test_calculate_fee_all_modes(self) -> None:
        car_hour = int(DEFAULT_PRICING["car"]["per_hour"])
        car_night = int(DEFAULT_PRICING["car"]["flat_overnight"])
        bike_turn = int(DEFAULT_PRICING["motorbike"]["per_turn"])
        bike_night = int(DEFAULT_PRICING["motorbike"]["flat_overnight"])
        entry = datetime(2026, 12, 26, 8, 0, 0)

        self.assertEqual(
            db.calculate_fee(
                {"vehicle_type": "motorbike", "entry_time": entry.isoformat(timespec="seconds"), "is_monthly": 1},
                entry + timedelta(hours=10),
            ),
            0,
        )
        self.assertEqual(
            db.calculate_fee(
                {"vehicle_type": "motorbike", "entry_time": entry.isoformat(timespec="seconds"), "is_monthly": 0},
                entry + timedelta(hours=5),
            ),
            bike_turn,
        )
        self.assertEqual(
            db.calculate_fee(
                {"vehicle_type": "motorbike", "entry_time": "2026-12-26T22:00:00", "is_monthly": 0},
                datetime(2026, 12, 27, 7, 0, 0),
            ),
            bike_night,
        )
        self.assertEqual(
            db.calculate_fee(
                {"vehicle_type": "car", "entry_time": entry.isoformat(timespec="seconds"), "is_monthly": 0},
                entry + timedelta(hours=2, minutes=15),
            ),
            3 * car_hour,
        )
        self.assertEqual(
            db.calculate_fee(
                {"vehicle_type": "car", "entry_time": entry.isoformat(timespec="seconds"), "is_monthly": 0},
                entry + timedelta(hours=26),
            ),
            car_night + 2 * car_hour,
        )
        with self.assertRaises(ValueError):
            db.calculate_fee(
                {"vehicle_type": "car", "entry_time": entry.isoformat(timespec="seconds"), "is_monthly": 0},
                entry - timedelta(minutes=5),
            )

    def test_exit_stats_history_mode_csv_and_logs(self) -> None:
        sid1 = db.create_entry_session("51G-123.45", "car", "in_c.jpg", "AUTO", 0.95, False)
        sid2 = db.create_entry_session("59X1-888.88", "motorbike", "in_m.jpg", "AUTO", 0.88, False)

        # Vào AUTO nhưng ra MANUAL -> cả phiên phải được phân loại là MANUAL
        out1 = db.complete_exit_session(sid1, "out_c.jpg", 30000, "MANUAL")
        self.assertEqual(out1["status"], "OUT")
        self.assertEqual(out1["exit_mode"], "MANUAL")
        self.assertEqual(out1["fee"], 30000)

        with self.assertRaises(ValueError):
            db.complete_exit_session(sid1, "out_c2.jpg", 30000, "AUTO")
        with self.assertRaises(ValueError):
            db.complete_exit_session(sid2, "out_m.jpg", True, "AUTO")

        stats = db.get_dashboard_stats()
        self.assertEqual(stats["active_cars"], 0)
        self.assertEqual(stats["active_motorbikes"], 1)
        self.assertEqual(stats["today_revenue"], 30000)
        self.assertEqual(stats["total_revenue"], 30000)
        self.assertEqual(stats["auto_rate"], 50.0)
        self.assertEqual(stats["manual_rate"], 50.0)

        # Không bị lọt vào cả hai bộ lọc
        self.assertEqual([r["id"] for r in db.query_history(mode="MANUAL")], [sid1])
        self.assertEqual([r["id"] for r in db.query_history(mode="AUTO")], [sid2])
        self.assertEqual([r["id"] for r in db.list_active_sessions("59x1")], [sid2])

        csv_bytes = db.export_history_csv()
        self.assertTrue(csv_bytes.startswith(b"\xef\xbb\xbf"))
        rows = list(csv.reader(io.StringIO(csv_bytes.decode("utf-8-sig"))))
        self.assertEqual(rows[0], ["plate_number", "vehicle_type", "entry_time", "exit_time", "fee", "mode"])
        self.assertEqual(len(rows), 3)

        db.write_log("BARRIER_OPEN", "Mở barrier làn vào", plate="51G-123.45", user="auto")
        db.write_log("MANUAL_EDIT", "Sửa biển số thủ công", plate="59X1-888.88", user="bao_ve_1")
        logs = db.get_logs(limit=1)
        self.assertEqual(len(logs), 1)
        self.assertEqual(logs[0]["event_type"], "MANUAL_EDIT")
        self.assertEqual(logs[0]["plate_key"], "59X188888")


if __name__ == "__main__":
    unittest.main()