"""TV3: Hậu xử lý, chuẩn hóa định dạng biển số Việt Nam và sinh khóa plate_key."""

import re


VN_PLATE_PATTERNS = [
    re.compile(r"^\d{2}[A-Z]{1,2}\d?-?\d{4,5}$"),
    re.compile(r"^\d{2}[A-Z]{1,2}\d?-\d{3}\.\d{2}$"),
]


def make_plate_key(plate_number: str) -> str:
    """Sinh khóa biển số chuẩn hóa để lưu và so khớp trong DB (vd: '29B1-123.45' -> '29B112345')."""
    if not plate_number:
        return ""
    return re.sub(r"[^A-Z0-9]", "", str(plate_number).upper())


def normalize_vn_plate(raw_text: str) -> tuple[str, bool]:
    """Chuẩn hóa chuỗi ký tự thô và tự sửa lỗi nhầm ký tự theo quy chuẩn biển VN.

    TODO(TV3): Cài đặt bảng ánh xạ sửa lỗi theo vị trí (0<->O, 1<->I, 8<->B, 5<->S, 2<->Z)
    và định dạng chuẩn dấu '-' / '.' cho biển 1 dòng (30A-123.45) & 2 dòng (29B1-123.45).
    """
    cleaned = make_plate_key(raw_text)
    if not cleaned:
        return "", False

    is_valid = any(p.match(cleaned) for p in VN_PLATE_PATTERNS)
    return cleaned, is_valid
