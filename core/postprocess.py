"""TV3: Hậu xử lý và chuẩn hóa định dạng biển số Việt Nam."""

import re


VN_PLATE_PATTERNS = [
    re.compile(r"^\d{2}[A-Z]{1,2}\d?-?\d{4,5}$"),
    re.compile(r"^\d{2}[A-Z]{1,2}\d?-\d{3}\.\d{2}$"),
]


def normalize_vn_plate(raw_text: str) -> tuple[str, bool]:
    """Chuẩn hóa chuỗi ký tự thô và tự sửa lỗi nhầm ký tự theo quy chuẩn biển VN.

    TODO(TV3): Cài đặt bảng ánh xạ sửa lỗi theo vị trí (0<->O, 1<->I, 8<->B, 5<->S)
    và định dạng chuẩn dấu '-' / '.' cho biển 1 dòng & 2 dòng.
    """
    cleaned = re.sub(r"[^A-Z0-9]", "", raw_text.upper())
    if not cleaned:
        return "", False

    is_valid = any(p.match(cleaned) for p in VN_PLATE_PATTERNS)
    return cleaned, is_valid
