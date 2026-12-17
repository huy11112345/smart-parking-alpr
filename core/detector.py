"""TV2: Phát hiện loại phương tiện, cắt vùng biển số và chọn khung hình nét nhất bằng YOLO."""

from typing import Any

from config import COCO_MODEL_PATH, PLATE_MODEL_PATH


def detect_vehicle_and_plate(image_bgr: Any) -> dict[str, Any]:
    """Phát hiện loại xe và vùng biển số từ ảnh BGR.

    Quy tắc ánh xạ nhãn COCO về hợp đồng chung:
        - motorcycle -> "motorbike"
        - car, bus, truck -> "car"
        - còn lại -> "unknown"

    TODO(TV2):
        1. Tải mô hình YOLO pretrained từ COCO_MODEL_PATH (offline) để nhận diện loại xe.
        2. Tải trọng số PLATE_MODEL_PATH (models/best_plate.pt) để phát hiện khung biển số.
        3. Cắt plate_crop (có đệm biên padding hợp lý) và vẽ khung lên annotated_image.
    """
    if not PLATE_MODEL_PATH.exists():
        return {
            "vehicle_type": "car",
            "vehicle_conf": 0.94,
            "plate_crop": image_bgr,
            "plate_bbox": None,
            "plate_conf": 0.91,
            "annotated_image": image_bgr,
        }

    raise NotImplementedError(
        f"TODO(TV2): Cài đặt suy luận YOLO với {COCO_MODEL_PATH.name} và {PLATE_MODEL_PATH.name}"
    )


def select_best_frame(frames: list[Any]) -> tuple[Any, dict[str, Any]]:
    """Chọn khung hình tốt nhất từ danh sách khung hình video/webcam.

    TODO(TV2):
        - Lấy mẫu 3-5 khung/giây, ưu tiên khung có plate_conf cao nhất,
          vùng biển đủ lớn (ưu tiên xe gần camera nhất) và độ nét Laplacian cao.
        - Trả về (best_frame, detect_result).
    """
    if not frames:
        return None, {
            "vehicle_type": "unknown",
            "vehicle_conf": 0.0,
            "plate_crop": None,
            "plate_bbox": None,
            "plate_conf": 0.0,
            "annotated_image": None,
        }

    best_frame = frames[0]
    return best_frame, detect_vehicle_and_plate(best_frame)
