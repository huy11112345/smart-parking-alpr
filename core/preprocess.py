"""TV3: Tiền xử lý ảnh biển số bằng OpenCV trước khi đưa vào bộ đọc OCR."""

import cv2
import numpy as np

MIN_HEIGHT_PX = 96
MAX_HEIGHT_PX = 480
MAX_DESKEW_DEG = 15.0

USE_RESIZE = True
USE_DESKEW = False      # cct-s-v2-global-model tự chịu nghiêng tốt; bật True chỉ khi ảnh đã cắt sát biển


def _resize_height(img):
    h = img.shape[0]
    if h < MIN_HEIGHT_PX:
        s = MIN_HEIGHT_PX / h
        return cv2.resize(img, None, fx=s, fy=s, interpolation=cv2.INTER_CUBIC)
    if h > MAX_HEIGHT_PX:
        s = MAX_HEIGHT_PX / h
        return cv2.resize(img, None, fx=s, fy=s, interpolation=cv2.INTER_AREA)
    return img


def _deskew_bgr(img):
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY) if img.ndim == 3 else img
    edges = cv2.Canny(gray, 50, 150)
    lines = cv2.HoughLinesP(
        edges, 1, np.pi / 180, threshold=50,
        minLineLength=gray.shape[1] // 3, maxLineGap=10,
    )
    if lines is None:
        return img
    angles = []
    for x1, y1, x2, y2 in lines.reshape(-1, 4):
        a = np.degrees(np.arctan2(y2 - y1, x2 - x1))
        if abs(a) < MAX_DESKEW_DEG:
            angles.append(a)
    if not angles:
        return img
    angle = float(np.median(angles))
    h, w = img.shape[:2]
    M = cv2.getRotationMatrix2D((w / 2, h / 2), angle, 1.0)
    return cv2.warpAffine(
        img, M, (w, h),
        flags=cv2.INTER_CUBIC,
        borderMode=cv2.BORDER_REPLICATE,
    )


def preprocess_plate(plate_crop):
    """Nhận ảnh BGR cắt biển, chuẩn hóa kích thước (giữ ảnh màu BGR cho fast-plate-ocr)."""
    img = plate_crop
    if USE_RESIZE:
        img = _resize_height(img)
    if USE_DESKEW:
        img = _deskew_bgr(img)
    return img