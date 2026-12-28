"""TV3: Hậu xử lý, chuẩn hóa biển số Việt Nam và sinh khóa plate_key."""

import re

# Vị trí phải là số: đổi chữ hay nhầm -> số
TO_DIGIT = {
    "O": "0", "Q": "0", "D": "0", "I": "1", "L": "1",
    "B": "8", "S": "5", "Z": "2", "G": "6", "T": "7",
}
# Vị trí phải là chữ: đổi số hay nhầm -> chữ
TO_LETTER = {"0": "O", "1": "I", "8": "B", "5": "S", "2": "Z", "6": "G", "4": "A"}

# Chữ cái không dùng làm seri trên biển dân sự VN (dễ nhầm với 1, 0)
INVALID_VN_SERIES_LETTERS = {"I", "O", "Q"}

# Khóa sau khi bỏ dấu: 2 số + 1-2 chữ + 4-6 số
VN_KEY_RE = re.compile(r"^\d{2}[A-Z]{1,2}\d{4,6}$")


def make_plate_key(plate_number: str) -> str:
    """'29B1-123.45' -> '29B112345'; '29-MĐ1 001.60' -> '29MD100160'. Dùng chung cho TV1 và TV4."""
    if not plate_number:
        return ""
    text = str(plate_number).upper().replace("Đ", "D")
    return re.sub(r"[^A-Z0-9]", "", text)


def _fix_positions(key: str) -> str:
    """2 ký tự đầu là số; ký tự thứ 3 là chữ; phần còn lại là số (trừ seri 2 chữ hợp lệ)."""
    chars = list(key)
    for i in range(min(2, len(chars))):
        chars[i] = TO_DIGIT.get(chars[i], chars[i])
    if len(chars) > 2:
        chars[2] = TO_LETTER.get(chars[2], chars[2])
    start = 3
    if (
        len(chars) > 3
        and chars[3].isalpha()
        and chars[3] not in INVALID_VN_SERIES_LETTERS
    ):  # seri 2 chữ hợp lệ, vd: 29AA...; còn 59VI -> giữ start=3 để đổi I -> 1
        start = 4
    for i in range(start, len(chars)):
        chars[i] = TO_DIGIT.get(chars[i], chars[i])
    return "".join(chars)


def _format(key: str) -> str:
    """'29B112345' -> '29B1-123.45'; '30A12345' -> '30A-123.45'; '30A1234' -> '30A-1234'."""
    m = re.match(r"^(\d{2}[A-Z]{1,2})(\d+)$", key)
    if not m:
        return key
    head, digits = m.groups()
    if len(digits) == 6:  # số đầu sau chữ là số seri (vd: 29B1...)
        head += digits[0]
        digits = digits[1:]
    if len(digits) == 5:
        return f"{head}-{digits[:3]}.{digits[3:]}"
    return f"{head}-{digits}"


def normalize_vn_plate(raw_text: str) -> tuple[str, bool]:
    """Chuẩn hóa chuỗi OCR đã ghép, sửa nhầm ký tự, trả về (plate_number, is_valid)."""
    key = make_plate_key(raw_text)
    if not key:
        return "", False
    key = _fix_positions(key)
    if not VN_KEY_RE.match(key):
        return key, False
    return _format(key), True