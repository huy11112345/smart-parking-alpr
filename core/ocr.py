"""TV3: Nhận diện ký tự quang học (OCR) cho biển số 1 dòng và 2 dòng."""

from typing import Any

from core.postprocess import normalize_vn_plate
from core.preprocess import preprocess_plate


def recognize_plate(plate_crop: Any) -> dict[str, Any]:
    """Đọc ký tự biển số từ ảnh cắt plate_crop.

    TODO(TV3):
        1. Gọi preprocess_plate(plate_crop).
        2. Dùng EasyOCR đọc ký tự, phân cụm theo trục Y để hỗ trợ biển 1 dòng & 2 dòng.
        3. Gọi normalize_vn_plate() và tổng hợp điểm tin cậy ocr_conf.
    """
    processed = preprocess_plate(plate_crop)
    raw_text = "30A12345"
    plate_number, is_valid = normalize_vn_plate(raw_text)

    return {
        "raw_text": raw_text,
        "plate_number": plate_number,
        "ocr_conf": 0.92,
        "is_valid_format": is_valid,
        "line_type": "1-line",
        "processed_crop": processed,
    }
