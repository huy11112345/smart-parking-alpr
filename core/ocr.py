"""TV3: Nhận diện ký tự biển số bằng fast-plate-ocr (ONNX) hỗ trợ biển 1 dòng & 2 dòng."""

from typing import Any

import cv2
import numpy as np

from core.postprocess import make_plate_key, normalize_vn_plate
from core.preprocess import preprocess_plate

# Model CCT-S v2 chuyên đọc biển số 1 dòng & 2 dòng (nạp lười Singleton để khởi động app nhanh)
_recognizer: Any = None


def _get_recognizer() -> Any:
    global _recognizer
    if _recognizer is None:
        from fast_plate_ocr import LicensePlateRecognizer
        _recognizer = LicensePlateRecognizer("cct-s-v2-global-model")
    return _recognizer

SQUARE_ASPECT_THRESHOLD = 2.2   # w / h < 2.2 => biển vuông 2 dòng


def _extract_text_and_conf(output: Any) -> tuple[str, float]:
    """Tương thích cả 2 kiểu trả về (tuple hoặc PlatePrediction) của fast-plate-ocr."""
    if isinstance(output, tuple) and len(output) == 2:
        plates, probs = output
        text = str(plates[0]) if plates else ""
        arr = np.asarray(probs[0], dtype=float).ravel()
        valid_probs = [p for ch, p in zip(text, arr) if ch != "_"]
        conf = float(np.mean(valid_probs)) if valid_probs else (float(np.mean(arr)) if arr.size else 0.0)
        return text.replace("_", ""), conf

    pred = output[0] if isinstance(output, list) and output else output
    if hasattr(pred, "text") or hasattr(pred, "plate"):
        text = str(getattr(pred, "text", getattr(pred, "plate", "")))
        raw_conf = getattr(pred, "confidence", getattr(pred, "char_probs", 0.0))
        if isinstance(raw_conf, (int, float)):
            conf = float(raw_conf)
        else:
            arr = np.asarray(raw_conf, dtype=float).ravel()
            valid_probs = [p for ch, p in zip(text, arr) if ch != "_"]
            conf = float(np.mean(valid_probs)) if valid_probs else (float(np.mean(arr)) if arr.size else 0.0)
        return text.replace("_", ""), conf

    return str(pred).replace("_", ""), 0.0


def recognize_plate(plate_crop: Any) -> dict[str, Any]:
    """Đọc ký tự biển số từ ảnh cắt plate_crop (BGR)."""
    processed = preprocess_plate(plate_crop)
    h, w = processed.shape[:2]
    line_type = "2-line" if (w / max(h, 1)) < SQUARE_ASPECT_THRESHOLD else "1-line"

    rgb = (
        cv2.cvtColor(processed, cv2.COLOR_BGR2RGB)
        if processed.ndim == 3
        else cv2.cvtColor(processed, cv2.COLOR_GRAY2RGB)
    )

    output = _get_recognizer().run(rgb, return_confidence=True)
    raw_text, ocr_conf = _extract_text_and_conf(output)
    plate_number, is_valid = normalize_vn_plate(raw_text)

    if not plate_number:
        line_type = "unknown"

    return {
        "raw_text": raw_text,
        "plate_number": plate_number,
        "plate_key": make_plate_key(plate_number),
        "ocr_conf": round(ocr_conf, 2),
        "is_valid_format": is_valid,
        "line_type": line_type,
        "processed_crop": processed,
    }