# Smart Parking ALPR — Hệ thống nhận diện biển số xe & quản lý bãi đỗ xe thông minh

> **Đề tài 20 (Hình thức 1 – Mức 3):** Xây dựng ứng dụng nhận diện biển số xe và phương tiện hỗ trợ tự động hóa quy trình quản lý bãi đỗ xe.  
> 📄 **Tài liệu kỹ thuật chính (Luồng hệ thống, SRS, Phạm vi MVP & Hợp đồng giao tiếp):** Xem tại [`docs/SRS_MVP.md`](docs/SRS_MVP.md)

## 1. Công nghệ & Quy ước dùng chung
* **Ngôn ngữ:** Python 3.10+ (100% Python, hỗ trợ chạy **Offline** khi bảo vệ)
* **AI Phát hiện xe & biển số:** `Ultralytics YOLO` (YOLOv8n / YOLO11n)
* **Xử lý ảnh & OCR:** `OpenCV` + `fast-plate-ocr` (`cct-s-v2-global-model`, ONNX ~5 MB, ~50ms/ảnh CPU; có thực nghiệm đối chứng với `EasyOCR`)
* **Cơ sở dữ liệu:** `SQLite` (`sqlite3`) + `Pandas`
* **Giao diện vận hành:** `Streamlit` + `Plotly` (3 tab, mô phỏng barrier & chế độ Tự động / Bán tự động)
* **Quy ước dữ liệu:**
  * Loại xe chỉ dùng 3 giá trị: `"car" | "motorbike" | "unknown"`.
  * Hiển thị biển số dạng `"29B1-123.45"` (`plate_number`); lưu & so khớp bằng `plate_key = make_plate_key(plate_number)` (`"29B112345"`).
  * Ngưỡng tự động đặt tại `config.py` (`AUTO_THRESHOLD = 0.85`).
  * Ảnh chụp lưu tại `storage/captures/YYYYMMDD/{IN|OUT}_{timestamp}.jpg`.

## 2. Cấu trúc thư mục & Phân công phụ trách

```text
smart-parking-alpr/
├── app.py                  # TV5: Giao diện Streamlit (3 tab, gọi qua controller.py & db.py)
├── config.py               # TV1: Cấu hình dùng chung (AUTO_THRESHOLD, đường dẫn model/DB/ảnh)
├── docs/
│   └── SRS_MVP.md          # TV1: Luồng hệ thống, SRS rút gọn, phạm vi MVP & Interface Contract
├── core/
│   ├── __init__.py
│   ├── controller.py       # TV1: Luồng Vào/Ra, process_video(), AUTO_OPEN / MANUAL_CONFIRM / DENY
│   ├── detector.py         # TV2: YOLO phát hiện loại xe, cắt biển số & select_best_frame()
│   ├── preprocess.py       # TV3: Tiền xử lý ảnh biển số (OpenCV)
│   ├── ocr.py              # TV3: fast-plate-ocr (ONNX) đọc biển 1 dòng & 2 dòng (~50ms CPU)
│   └── postprocess.py      # TV3: Chuẩn hóa Regex biển VN & make_plate_key()
├── database/
│   ├── __init__.py
│   └── db.py               # TV4: SQLite, vé tháng CRUD, tìm gần đúng, tính phí, logs, thống kê, CSV
├── scripts/
│   └── eval_e2e.py         # TV1: Đánh giá End-to-End toàn hệ thống (Mục 4.6)
├── models/
│   ├── easyocr/            # TV3: Trọng số EasyOCR (nếu chạy đối chứng Baseline)
│   └── .gitkeep            # TV2: Đặt best_plate.pt & yolov8n.pt tại models/ (fast-plate-ocr tự cache offline)
├── storage/captures/       # Ảnh chụp xe vào/ra theo ngày (YYYYMMDD/)
├── samples/                # Ảnh/video mẫu kiểm thử chung
├── requirements.txt
└── README.md
```

## 3. Hướng dẫn cài đặt & chạy thử

```bash
# 1. Tạo môi trường ảo
python -m venv .venv

# 2. Kích hoạt môi trường ảo (Windows PowerShell)
.\.venv\Scripts\Activate.ps1

# 3. Cài đặt thư viện
pip install -r requirements.txt

# 4. Chạy ứng dụng Streamlit
streamlit run app.py
```

## 4. Quy tắc làm việc Git cho nhóm 5 người

* **Không ai commit trực tiếp lên `main`** (kể cả TV1). Mọi thay đổi vào `main` đi qua Pull Request; PR của TV1 do một thành viên khác review chéo.
* Mỗi thành viên làm việc trên nhánh riêng đã tạo sẵn:
  * TV1: `feat/tv1-controller`
  * TV2: `feat/tv2-detector`
  * TV3: `feat/tv3-ocr`
  * TV4: `feat/tv4-db`
  * TV5: `feat/tv5-ui`
* Quy trình hằng tuần:
  1. `git checkout <nhánh-của-mình>`
  2. `git pull origin main` *(đồng bộ code mới nhất)*
  3. Code & test cục bộ → `git add .` → `git commit -m "feat(...): mô tả ngắn"`
  4. `git push origin <nhánh-của-mình>` → Tạo **Pull Request** trên GitHub để duyệt ghép vào `main`.
