"""Cấu hình dùng chung toàn hệ thống Smart Parking ALPR (TV1 quản lý)."""

from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent

# Thư mục lưu trọng số mô hình (phục vụ chạy offline 100%)
MODELS_DIR = BASE_DIR / "models"
PLATE_MODEL_PATH = MODELS_DIR / "best_plate.pt"
COCO_MODEL_PATH = MODELS_DIR / "yolov8n.pt"
OCR_MODEL_NAME = "cct-s-v2-global-model"
OCR_MODEL_DIR = MODELS_DIR / "ocr"
EASYOCR_MODEL_DIR = MODELS_DIR / "easyocr"  # giữ tương thích cho đối chứng Baseline

# Cơ sở dữ liệu & ảnh chụp vào/ra
DB_PATH = BASE_DIR / "parking.db"
CAPTURES_DIR = BASE_DIR / "storage" / "captures"

# Ngưỡng tự động mở barrier (mặc định 0.85; TV3 hiệu chỉnh ở Tuần 4, TV1 cập nhật)
AUTO_THRESHOLD: float = 0.85

# Quy ước loại phương tiện thống nhất toàn hệ thống
VALID_VEHICLE_TYPES: tuple[str, ...] = ("car", "motorbike", "unknown")

# Sức chứa mặc định theo loại phương tiện
DEFAULT_CAPACITY: dict[str, int] = {
    "car": 30,
    "motorbike": 100,
}

# Bảng giá mặc định (VND) dùng khi khởi tạo SQLite
DEFAULT_PRICING: dict[str, dict[str, int]] = {
    "car": {"per_hour": 20000, "flat_overnight": 50000},
    "motorbike": {"per_turn": 5000, "flat_overnight": 10000},
}

# Khoảng cách Levenshtein tối đa khi tìm ứng viên biển số gần đúng ở Làn Ra
FUZZY_MAX_DISTANCE: int = 2
