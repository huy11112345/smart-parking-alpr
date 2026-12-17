"""TV1: Script đánh giá End-to-End toàn hệ thống cho Mục 4.6 của báo cáo.

Chạy trên >= 50 cặp ảnh vào/ra có nhãn biển số đúng (ground truth) để đo:
- Tỷ lệ đọc đúng toàn bộ biển số của cả pipeline (Detection + OCR + Postprocess)
- Tỷ lệ AUTO_OPEN vs MANUAL_CONFIRM
- Tỷ lệ mở cổng sai (False Auto-Open Rate)
- Thời gian xử lý trung bình mỗi xe (ms/xe)
"""

from pathlib import Path
import time

from config import AUTO_THRESHOLD


def evaluate_end_to_end(dataset_dir: Path, threshold: float = AUTO_THRESHOLD) -> dict:
    """TODO(TV1): Nạp tập cặp ảnh vào/ra + nhãn ground truth, gọi controller và tổng hợp chỉ số."""
    start = time.perf_counter()
    elapsed_ms = (time.perf_counter() - start) * 1000.0
    return {
        "dataset_dir": str(dataset_dir),
        "threshold": threshold,
        "total_pairs": 0,
        "exact_match_rate": 0.0,
        "auto_open_rate": 0.0,
        "manual_confirm_rate": 0.0,
        "false_auto_open_rate": 0.0,
        "avg_latency_ms": round(elapsed_ms, 2),
    }


if __name__ == "__main__":
    sample_dir = Path(__file__).resolve().parent.parent / "samples"
    summary = evaluate_end_to_end(sample_dir)
    print("End-to-End Evaluation Summary (stub):", summary)
