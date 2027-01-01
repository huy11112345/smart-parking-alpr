"""TV2: Phát hiện loại phương tiện, cắt vùng biển số và chọn khung hình nét nhất bằng YOLO."""

from __future__ import annotations

import math
from pathlib import Path
import threading
from typing import Any

import cv2
import numpy as np

from config import COCO_MODEL_PATH, PLATE_MODEL_PATH

# Cấu hình suy luận mặc định (nhẹ, chạy mượt trên CPU laptop khi bảo vệ offline)
VEHICLE_CONF_THRESHOLD: float = 0.25           # Bậc 1: ngưỡng chuẩn nhận diện xe
VEHICLE_FALLBACK_CONF_THRESHOLD: float = 0.10  # Bậc 2: ngưỡng cứu ảnh cận cảnh (gọi COCO 1 lần)
CAR_LONG_PLATE_ASPECT_THRESHOLD: float = 2.2   # Bậc 3: biển dài 1 dòng VN -> chắc chắn là ô tô
CAR_LONG_PLATE_FALLBACK_CONF: float = 0.35
PLATE_CONF_THRESHOLD: float = 0.25
VEHICLE_IMGSZ: int = 640
PLATE_IMGSZ: int = 640
PLATE_PADDING_RATIO: float = 0.08  # đệm biên 8% (nằm trong khoảng 5-10%)

# Trọng số chấm điểm chọn khung hình tốt nhất từ video
FRAME_SCORE_WEIGHT_CONF: float = 0.45
FRAME_SCORE_WEIGHT_SHARPNESS: float = 0.35
FRAME_SCORE_WEIGHT_AREA: float = 0.20

# Ánh xạ nhãn COCO (cả ID chuẩn lẫn tên lớp) về hợp đồng chung của hệ thống
_COCO_VEHICLE_CLASS_IDS: tuple[int, ...] = (2, 3, 5, 7)  # car, motorcycle, bus, truck
_VEHICLE_LABEL_MAP: dict[str, str] = {
    "motorcycle": "motorbike",
    "car": "car",
    "bus": "car",
    "truck": "car",
}

# Bộ nhớ đệm Singleton cho mô hình YOLO (khởi tạo 1 lần duy nhất, an toàn đa luồng)
_MODEL_LOCK = threading.Lock()
_COCO_MODEL: Any = None
_PLATE_MODEL: Any = None


def _empty_result(annotated_image: Any = None) -> dict[str, Any]:
    """Trả về cấu trúc kết quả chuẩn khi không phát hiện được biển số hoặc ảnh không hợp lệ."""
    return {
        "vehicle_type": "unknown",
        "vehicle_conf": 0.0,
        "plate_crop": None,
        "plate_bbox": None,
        "plate_conf": 0.0,
        "annotated_image": annotated_image,
    }


def _load_yolo_model(model_path: Path | str, model_desc: str) -> Any:
    """Tải mô hình Ultralytics YOLO từ đường dẫn cục bộ (phục vụ chạy offline 100%)."""
    model_path = Path(model_path)
    if not model_path.exists():
        raise FileNotFoundError(
            f"Không tìm thấy trọng số {model_desc} tại '{model_path}'. "
            f"Hãy đặt file '{model_path.name}' vào thư mục '{model_path.parent}' trước khi chạy."
        )
    from ultralytics import YOLO

    return YOLO(str(model_path))


def _get_models() -> tuple[Any, Any]:
    """Lấy cặp mô hình (coco_model, plate_model) từ cache toàn cục (Singleton)."""
    global _COCO_MODEL, _PLATE_MODEL
    if _COCO_MODEL is not None and _PLATE_MODEL is not None:
        return _COCO_MODEL, _PLATE_MODEL

    with _MODEL_LOCK:
        if _COCO_MODEL is None:
            _COCO_MODEL = _load_yolo_model(COCO_MODEL_PATH, "nhận diện phương tiện (COCO)")
        if _PLATE_MODEL is None:
            _PLATE_MODEL = _load_yolo_model(PLATE_MODEL_PATH, "phát hiện biển số")
    return _COCO_MODEL, _PLATE_MODEL


def _clamp_bbox(
    x1: float,
    y1: float,
    x2: float,
    y2: float,
    img_w: int,
    img_h: int,
) -> tuple[int, int, int, int]:
    """Kẹp tọa độ bounding box vào trong phạm vi kích thước ảnh [0..W, 0..H]."""
    ix1 = max(0, min(int(round(x1)), img_w))
    iy1 = max(0, min(int(round(y1)), img_h))
    ix2 = max(0, min(int(round(x2)), img_w))
    iy2 = max(0, min(int(round(y2)), img_h))
    return ix1, iy1, ix2, iy2


def _extract_detections(result: Any, img_w: int, img_h: int) -> list[dict[str, Any]]:
    """Trích xuất danh sách bbox (x1, y1, x2, y2, conf, cls_id, name) từ đối tượng Results của YOLO."""
    boxes = getattr(result, "boxes", None)
    if boxes is None or len(boxes) == 0:
        return []

    names = getattr(result, "names", {}) or {}
    xyxy_arr = boxes.xyxy.cpu().numpy() if hasattr(boxes.xyxy, "cpu") else np.asarray(boxes.xyxy)
    conf_arr = boxes.conf.cpu().numpy() if hasattr(boxes.conf, "cpu") else np.asarray(boxes.conf)
    cls_arr = boxes.cls.cpu().numpy() if hasattr(boxes.cls, "cpu") else np.asarray(boxes.cls)

    detections: list[dict[str, Any]] = []
    for xyxy, conf, cls_val in zip(xyxy_arr, conf_arr, cls_arr):
        x1, y1, x2, y2 = _clamp_bbox(xyxy[0], xyxy[1], xyxy[2], xyxy[3], img_w, img_h)
        if x2 <= x1 or y2 <= y1:
            continue
        cls_id = int(cls_val)
        raw_name = str(names.get(cls_id, "")).strip().lower()
        detections.append(
            {
                "bbox": (x1, y1, x2, y2),
                "conf": float(conf),
                "cls_id": cls_id,
                "name": raw_name,
                "area": (x2 - x1) * (y2 - y1),
            }
        )
    return detections


def _map_vehicle_label(cls_id: int, raw_name: str) -> str | None:
    """Ánh xạ nhãn COCO về 'car' | 'motorbike', hoặc None nếu không phải phương tiện cần theo dõi."""
    if raw_name in _VEHICLE_LABEL_MAP:
        return _VEHICLE_LABEL_MAP[raw_name]
    if cls_id == 3:
        return "motorbike"
    if cls_id in (2, 5, 7):
        return "car"
    return None


def _point_to_bbox_distance(px: float, py: float, bbox: tuple[int, int, int, int]) -> float:
    """Khoảng cách Euclid ngắn nhất từ điểm (px, py) tới hình chữ nhật bbox (0 nếu nằm bên trong)."""
    x1, y1, x2, y2 = bbox
    dx = max(x1 - px, 0.0, px - x2)
    dy = max(y1 - py, 0.0, py - y2)
    return math.hypot(dx, dy)


def _select_primary_plate(
    plate_dets: list[dict[str, Any]],
    img_w: int,
    img_h: int,
) -> dict[str, Any] | None:
    """Chọn biển số chính: kết hợp độ tin cậy cao và kích thước lớn (ưu tiên xe gần camera)."""
    if not plate_dets:
        return None
    img_area = max(1.0, float(img_w * img_h))

    def _rank_key(det: dict[str, Any]) -> tuple[float, float, int]:
        area_ratio = det["area"] / img_area
        score = det["conf"] * (area_ratio ** 0.25)
        return (score, det["conf"], det["area"])

    return max(plate_dets, key=_rank_key)


def _pick_vehicle_from_pool(
    vehicles: list[dict[str, Any]],
    plate_bbox: tuple[int, int, int, int] | None,
    max_dist_px: float | None = None,
) -> dict[str, Any] | None:
    """Chọn xe phù hợp nhất trong 1 tập ứng viên (ưu tiên chứa tâm biển số hoặc gần biển số nhất)."""
    if not vehicles:
        return None

    if plate_bbox is None:
        return max(vehicles, key=lambda v: (v["area"], v["conf"]))

    pcx = (plate_bbox[0] + plate_bbox[2]) / 2.0
    pcy = (plate_bbox[1] + plate_bbox[3]) / 2.0

    containing = [
        v for v in vehicles
        if v["bbox"][0] <= pcx <= v["bbox"][2] and v["bbox"][1] <= pcy <= v["bbox"][3]
    ]
    if containing:
        # Nếu nhiều khung xe chồng lấn đều chứa biển số, ưu tiên xe gần tâm biển & độ tin cậy cao
        def _contain_key(v: dict[str, Any]) -> tuple[float, float]:
            vcx = (v["bbox"][0] + v["bbox"][2]) / 2.0
            vcy = (v["bbox"][1] + v["bbox"][3]) / 2.0
            center_dist = math.hypot(pcx - vcx, pcy - vcy)
            return (-center_dist, v["conf"])

        return max(containing, key=_contain_key)

    if max_dist_px is not None:
        nearby = [
            v for v in vehicles
            if _point_to_bbox_distance(pcx, pcy, v["bbox"]) <= max_dist_px
        ]
        if not nearby:
            return None
        pool = nearby
    else:
        pool = vehicles

    return min(
        pool,
        key=lambda v: (_point_to_bbox_distance(pcx, pcy, v["bbox"]), -v["area"], -v["conf"]),
    )


def _select_primary_vehicle(
    coco_dets: list[dict[str, Any]],
    plate_bbox: tuple[int, int, int, int] | None,
) -> dict[str, Any] | None:
    """Phân loại phương tiện 3 bậc để xử lý tốt cả ảnh góc rộng lẫn ảnh cận cảnh bãi đỗ xe:

    - Bậc 1 (ưu tiên): Xe COCO đạt conf >= VEHICLE_CONF_THRESHOLD (0.25).
    - Bậc 2 (cứu ảnh cận cảnh): Khi Bậc 1 trống và có plate_bbox, xét xe COCO
      0.10 <= conf < 0.25 nhưng CHỈ nhận xe chứa tâm biển số hoặc rất gần biển số.
    - Bậc 3 (fallback hình học biển VN): Khi Bậc 1 & 2 vẫn trống và có plate_bbox,
      nếu tỷ lệ rộng/cao >= 2.2 (biển dài 1 dòng) -> gán "car" (conf=0.35).
      Trường hợp biển vuông/2 dòng (aspect < 2.2) giữ "unknown" để không nhầm ô tô 2 dòng với xe máy.
    """
    vehicles: list[dict[str, Any]] = []
    for det in coco_dets:
        mapped = _map_vehicle_label(det["cls_id"], det["name"])
        if mapped is None:
            continue
        item = dict(det)
        item["vehicle_type"] = mapped
        vehicles.append(item)

    # Bậc 1: ngưỡng chuẩn >= 0.25
    tier1 = [v for v in vehicles if v["conf"] >= VEHICLE_CONF_THRESHOLD]
    selected = _pick_vehicle_from_pool(tier1, plate_bbox)
    if selected is not None:
        return selected

    if plate_bbox is None:
        return None

    # Bậc 2: ngưỡng thấp 0.10 <= conf < 0.25, chỉ nhận xe chứa hoặc rất gần biển số
    px1, py1, px2, py2 = plate_bbox
    pw = max(0, px2 - px1)
    ph = max(0, py2 - py1)
    max_dist_px = max(20.0, 0.75 * max(pw, ph))
    tier2 = [
        v for v in vehicles
        if VEHICLE_FALLBACK_CONF_THRESHOLD <= v["conf"] < VEHICLE_CONF_THRESHOLD
    ]
    selected = _pick_vehicle_from_pool(tier2, plate_bbox, max_dist_px=max_dist_px)
    if selected is not None:
        return selected

    # Bậc 3: fallback hình học biển VN (chỉ ô tô có biển dài 1 dòng aspect >= 2.2)
    if ph > 0 and (pw / float(ph)) >= CAR_LONG_PLATE_ASPECT_THRESHOLD:
        return {
            "vehicle_type": "car",
            "conf": CAR_LONG_PLATE_FALLBACK_CONF,
            "bbox": None,
            "source": "aspect_fallback",
        }

    return None


def _crop_plate_with_padding(
    image_bgr: np.ndarray,
    bbox: tuple[int, int, int, int],
    padding_ratio: float = PLATE_PADDING_RATIO,
) -> np.ndarray | None:
    """Cắt vùng biển số có đệm biên 5-10% và kẹp chặt trong biên ảnh [0..W, 0..H]."""
    img_h, img_w = image_bgr.shape[:2]
    x1, y1, x2, y2 = bbox
    bw = x2 - x1
    bh = y2 - y1
    if bw <= 0 or bh <= 0:
        return None

    pad_x = max(2, int(round(bw * padding_ratio)))
    pad_y = max(2, int(round(bh * padding_ratio)))
    cx1, cy1, cx2, cy2 = _clamp_bbox(x1 - pad_x, y1 - pad_y, x2 + pad_x, y2 + pad_y, img_w, img_h)
    if cx2 <= cx1 or cy2 <= cy1:
        return None

    return image_bgr[cy1:cy2, cx1:cx2].copy()


def _draw_label_box(
    canvas: np.ndarray,
    bbox: tuple[int, int, int, int],
    label: str,
    color_bgr: tuple[int, int, int],
    text_color_bgr: tuple[int, int, int],
    thickness: int,
    font_scale: float,
) -> None:
    """Vẽ khung chữ nhật và nhãn chữ rõ ràng (có nền đặc, không bị tràn khỏi mép ảnh)."""
    img_h, img_w = canvas.shape[:2]
    x1, y1, x2, y2 = bbox
    cv2.rectangle(canvas, (x1, y1), (x2, y2), color_bgr, thickness)

    font = cv2.FONT_HERSHEY_SIMPLEX
    text_thickness = max(1, thickness - 1)
    (tw, th), baseline = cv2.getTextSize(label, font, font_scale, text_thickness)
    pad = 4

    # Đặt nhãn phía trên bbox; nếu sát mép trên ảnh thì chuyển xuống bên dưới cạnh trên
    if y1 - th - baseline - 2 * pad >= 0:
        bg_y1 = y1 - th - baseline - 2 * pad
        bg_y2 = y1
    else:
        bg_y1 = y1
        bg_y2 = min(img_h, y1 + th + baseline + 2 * pad)

    bg_x1 = max(0, min(x1, img_w - tw - 2 * pad))
    bg_x2 = min(img_w, bg_x1 + tw + 2 * pad)
    cv2.rectangle(canvas, (bg_x1, bg_y1), (bg_x2, bg_y2), color_bgr, -1)

    text_org = (bg_x1 + pad, bg_y2 - baseline - pad)
    cv2.putText(canvas, label, text_org, font, font_scale, text_color_bgr, text_thickness, cv2.LINE_AA)


def _compute_sharpness(crop_bgr: np.ndarray) -> float:
    """Đo độ nét vùng biển số bằng phương sai toán tử Laplacian (loại khung hình nhòe chuyển động)."""
    if crop_bgr is None or crop_bgr.size == 0:
        return 0.0
    gray = cv2.cvtColor(crop_bgr, cv2.COLOR_BGR2GRAY) if crop_bgr.ndim == 3 else crop_bgr
    return float(cv2.Laplacian(gray, cv2.CV_64F).var())


def _is_valid_image(image_bgr: Any) -> bool:
    """Kiểm tra đầu vào có phải ảnh numpy hợp lệ (không rỗng, ít nhất 2 chiều) hay không."""
    return (
        image_bgr is not None
        and isinstance(image_bgr, np.ndarray)
        and image_bgr.size > 0
        and image_bgr.ndim >= 2
    )


def _detect_primary_plate(image_bgr: np.ndarray, plate_model: Any) -> dict[str, Any]:
    """Chạy duy nhất mô hình phát hiện biển số, chọn biển chính và cắt vùng biển số kèm padding."""
    img_h, img_w = image_bgr.shape[:2]
    plate_results = plate_model(image_bgr, conf=PLATE_CONF_THRESHOLD, imgsz=PLATE_IMGSZ, verbose=False)
    plate_dets = _extract_detections(plate_results[0], img_w, img_h) if plate_results else []
    primary_plate = _select_primary_plate(plate_dets, img_w, img_h)

    if primary_plate is None:
        return {"plate_bbox": None, "plate_conf": 0.0, "plate_crop": None}

    plate_bbox = primary_plate["bbox"]
    plate_conf = primary_plate["conf"]
    plate_crop = _crop_plate_with_padding(image_bgr, plate_bbox, padding_ratio=PLATE_PADDING_RATIO)
    if plate_crop is None:
        return {"plate_bbox": None, "plate_conf": 0.0, "plate_crop": None}

    return {"plate_bbox": plate_bbox, "plate_conf": plate_conf, "plate_crop": plate_crop}


def _detect_primary_vehicle(
    image_bgr: np.ndarray,
    coco_model: Any,
    plate_bbox: tuple[int, int, int, int] | None,
) -> dict[str, Any] | None:
    """Chạy mô hình YOLO COCO đúng 1 lần ở ngưỡng conf=0.10 để phục vụ phân loại phương tiện 3 bậc."""
    img_h, img_w = image_bgr.shape[:2]
    coco_results = coco_model(
        image_bgr,
        conf=VEHICLE_FALLBACK_CONF_THRESHOLD,
        imgsz=VEHICLE_IMGSZ,
        classes=list(_COCO_VEHICLE_CLASS_IDS),
        verbose=False,
    )
    coco_dets = _extract_detections(coco_results[0], img_w, img_h) if coco_results else []
    return _select_primary_vehicle(coco_dets, plate_bbox)


def _build_detection_result(
    image_bgr: np.ndarray,
    primary_vehicle: dict[str, Any] | None,
    plate_bbox: tuple[int, int, int, int] | None,
    plate_conf: float,
    plate_crop: np.ndarray | None,
) -> dict[str, Any]:
    """Vẽ khung kết quả lên bản sao ảnh gốc và đóng gói dict theo Interface Contract."""
    img_h, img_w = image_bgr.shape[:2]
    vehicle_type = primary_vehicle["vehicle_type"] if primary_vehicle is not None else "unknown"
    vehicle_conf = primary_vehicle["conf"] if primary_vehicle is not None else 0.0

    annotated_image = image_bgr.copy()
    scale = max(img_w, img_h) / 1000.0
    thickness = max(2, int(round(2.5 * scale)))
    font_scale = max(0.5, round(0.65 * scale, 2))

    has_vehicle_bbox = primary_vehicle is not None and primary_vehicle.get("bbox") is not None
    if has_vehicle_bbox:
        _draw_label_box(
            annotated_image,
            primary_vehicle["bbox"],
            f"{vehicle_type} {vehicle_conf:.2f}",
            color_bgr=(255, 165, 0),
            text_color_bgr=(255, 255, 255),
            thickness=thickness,
            font_scale=font_scale,
        )

    if plate_bbox is not None:
        plate_label = (
            f"plate {plate_conf:.2f}"
            if (has_vehicle_bbox or vehicle_type == "unknown")
            else f"{vehicle_type} | plate {plate_conf:.2f}"
        )
        _draw_label_box(
            annotated_image,
            plate_bbox,
            plate_label,
            color_bgr=(0, 220, 0),
            text_color_bgr=(0, 0, 0),
            thickness=thickness,
            font_scale=font_scale,
        )

    return {
        "vehicle_type": vehicle_type,
        "vehicle_conf": vehicle_conf,
        "plate_crop": plate_crop,
        "plate_bbox": plate_bbox,
        "plate_conf": plate_conf,
        "annotated_image": annotated_image,
    }


def detect_vehicle_and_plate(image_bgr: Any) -> dict[str, Any]:
    """Phát hiện loại xe và vùng biển số từ ảnh BGR theo Interface Contract.

    Quy tắc ánh xạ nhãn COCO về hợp đồng chung:
        - motorcycle -> "motorbike"
        - car, bus, truck -> "car"
        - còn lại -> "unknown"

    Trả về dict gồm:
        vehicle_type, vehicle_conf, plate_crop, plate_bbox, plate_conf, annotated_image.
    """
    if not _is_valid_image(image_bgr):
        return _empty_result(annotated_image=None)

    coco_model, plate_model = _get_models()

    # 1. Phát hiện biển số trước để ưu tiên chọn đúng phương tiện chứa/gần biển số nhất
    plate_info = _detect_primary_plate(image_bgr, plate_model)

    # 2. Phát hiện loại phương tiện bằng YOLO COCO (gọi 1 lần ở conf=0.10 để phục vụ phân loại 3 bậc)
    primary_vehicle = _detect_primary_vehicle(image_bgr, coco_model, plate_info["plate_bbox"])

    # 3. Vẽ khung kết quả lên bản sao ảnh gốc để hiển thị trên Streamlit
    return _build_detection_result(
        image_bgr=image_bgr,
        primary_vehicle=primary_vehicle,
        plate_bbox=plate_info["plate_bbox"],
        plate_conf=plate_info["plate_conf"],
        plate_crop=plate_info["plate_crop"],
    )


def select_best_frame(frames: list[Any]) -> tuple[Any, dict[str, Any]]:
    """Chọn khung hình tốt nhất từ danh sách khung hình video (đã lấy mẫu 3-5 fps) theo 2 pha:

    - Pha 1 (Quét nhanh biển số): Chỉ chạy plate_model trên các frame hợp lệ để chọn
      primary_plate, cắt plate_crop và chấm điểm (0.45 * conf + 0.35 * norm_sharpness + 0.20 * norm_area).
    - Pha 2 (Hoàn thiện đúng 1 khung tốt nhất):
      * Nếu có ít nhất 1 frame có biển số: chạy coco_model (conf=0.10, lọc 3 bậc) và vẽ
        annotated_image đúng 1 lần duy nhất trên khung hình điểm cao nhất.
      * Nếu KHÔNG frame nào có biển số (fallback): chạy coco_model trên các frame hợp lệ để chọn
        frame có vehicle_conf cao nhất (hòa thì lấy khung giữa) kèm plate_crop = None.
    """
    if not frames:
        return None, _empty_result(annotated_image=None)

    valid_frames = [(idx, frame) for idx, frame in enumerate(frames) if _is_valid_image(frame)]
    if not valid_frames:
        mid_idx = len(frames) // 2
        return frames[mid_idx], _empty_result(annotated_image=None)

    coco_model, plate_model = _get_models()

    # Pha 1: Quét nhanh bằng plate_model trên toàn bộ khung hình hợp lệ
    candidates: list[dict[str, Any]] = []
    for idx, frame in valid_frames:
        plate_info = _detect_primary_plate(frame, plate_model)
        if plate_info["plate_crop"] is not None and plate_info["plate_bbox"] is not None:
            x1, y1, x2, y2 = plate_info["plate_bbox"]
            area = float(max(0, x2 - x1) * max(0, y2 - y1))
            sharpness = _compute_sharpness(plate_info["plate_crop"])
            candidates.append(
                {
                    "idx": idx,
                    "frame": frame,
                    "plate_info": plate_info,
                    "conf": float(plate_info["plate_conf"]),
                    "sharpness": sharpness,
                    "area": area,
                }
            )

    # Pha 2a: Có biển số -> chỉ chạy coco_model & vẽ annotated_image đúng 1 lần trên frame tốt nhất
    if candidates:
        max_sharpness = max(c["sharpness"] for c in candidates)
        max_area = max(c["area"] for c in candidates)

        def _composite_score(c: dict[str, Any]) -> tuple[float, float, float]:
            norm_sharpness = (c["sharpness"] / max_sharpness) if max_sharpness > 0.0 else 0.0
            norm_area = (c["area"] / max_area) if max_area > 0.0 else 0.0
            score = (
                FRAME_SCORE_WEIGHT_CONF * c["conf"]
                + FRAME_SCORE_WEIGHT_SHARPNESS * norm_sharpness
                + FRAME_SCORE_WEIGHT_AREA * norm_area
            )
            return (score, c["conf"], c["sharpness"])

        best = max(candidates, key=_composite_score)
        best_frame = best["frame"]
        plate_info = best["plate_info"]
        primary_vehicle = _detect_primary_vehicle(best_frame, coco_model, plate_info["plate_bbox"])
        best_det = _build_detection_result(
            image_bgr=best_frame,
            primary_vehicle=primary_vehicle,
            plate_bbox=plate_info["plate_bbox"],
            plate_conf=plate_info["plate_conf"],
            plate_crop=plate_info["plate_crop"],
        )
        return best_frame, best_det

    # Pha 2b (Fallback): Không khung nào có biển số -> chạy coco_model để ưu tiên khung thấy xe rõ nhất
    mid_idx = len(frames) // 2
    valid_map = {idx: frame for idx, frame in valid_frames}
    fallback_candidates: list[tuple[int, Any, dict[str, Any] | None, float]] = []
    for idx, frame in enumerate(frames):
        if idx in valid_map:
            primary_vehicle = _detect_primary_vehicle(frame, coco_model, plate_bbox=None)
            v_conf = float(primary_vehicle["conf"]) if primary_vehicle is not None else 0.0
            fallback_candidates.append((idx, frame, primary_vehicle, v_conf))
        else:
            fallback_candidates.append((idx, frame, None, 0.0))

    best_idx, best_frame, best_vehicle, _ = max(
        fallback_candidates,
        key=lambda item: (item[3], -abs(item[0] - mid_idx)),
    )
    if best_idx not in valid_map:
        return best_frame, _empty_result(annotated_image=None)

    best_det = _build_detection_result(
        image_bgr=best_frame,
        primary_vehicle=best_vehicle,
        plate_bbox=None,
        plate_conf=0.0,
        plate_crop=None,
    )
    return best_frame, best_det
