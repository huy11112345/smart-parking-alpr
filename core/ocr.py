"""TV3: Nhận diện ký tự quang học (OCR) offline bằng EasyOCR cho biển 1 dòng và 2 dòng."""

from typing import Any

from config import EASYOCR_MODEL_DIR
from core.postprocess import make_plate_key, normalize_vn_plate
from core.preprocess import preprocess_plate


def recognize_plate(plate_crop: Any) -> dict[str, Any]:
    """Đọc ký tự biển số từ ảnh cắt plate_crop.

    TODO(TV3):
        1. Gọi preprocess_plate(plate_crop).
        2. Khởi tạo EasyOCR offline với model_storage_directory=str(EASYOCR_MODEL_DIR).
        3. Phân cụm các text box theo trục Y để ghép đúng biển 1 dòng & 2 dòng.
        4. Gọi normalize_vn_plate() và tính ocr_conf (trung bình có trọng số theo số ký tự).
    """
    _ = EASYOCR_MODEL_DIR
    processed = preprocess_plate(plate_crop)
    raw_text = "30A12345"
    plate_number, is_valid = normalize_vn_plate(raw_text)

    return {
        "raw_text": raw_text,
        "plate_number": plate_number,
        "plate_key": make_plate_key(plate_number),
        "ocr_conf": 0.92,
        "is_valid_format": is_valid,
        "line_type": "1-line",
        "processed_crop": processed,
    }
