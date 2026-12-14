"""TV2: Phát hiện loại phương tiện và cắt vùng biển số bằng YOLO."""

from pathlib import Path
from typing import Any


MODEL_PATH = Path(__file__).resolve().parent.parent / "models" / "best_plate.pt"


def detect_vehicle_and_plate(image_bgr: Any) -> dict[str, Any]:
    """Phát hiện loại xe và vùng biển số từ ảnh BGR.

    TODO(TV2):
        1. Tải mô hình YOLO pretrained để nhận diện loại xe (car / motorbike).
        2. Tải trọng số models/best_plate.pt để phát hiện bounding box biển số.
        3. Cắt plate_crop (có đệm biên padding hợp lý) và vẽ khung lên annotated_image.
    """
    # Fallback giả lập khi chưa có file trọng số best_plate.pt
    if not MODEL_PATH.exists():
        return {
            "vehicle_type": "car",
            "vehicle_conf": 0.94,
            "plate_crop": image_bgr,
            "plate_bbox": None,
            "plate_conf": 0.91,
            "annotated_image": image_bgr,
        }

    raise NotImplementedError("TODO(TV2): Cài đặt suy luận YOLO với models/best_plate.pt")
