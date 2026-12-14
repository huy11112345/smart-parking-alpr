# Smart Parking ALPR — Hệ thống nhận diện biển số xe & quản lý bãi đỗ xe thông minh

> **Đề tài 20 (Hình thức 1 – Mức 3):** Xây dựng ứng dụng nhận diện biển số xe và phương tiện hỗ trợ tự động hóa quy trình quản lý bãi đỗ xe.

## 1. Công nghệ sử dụng
* **Ngôn ngữ:** Python 3.10+
* **AI Phát hiện xe & biển số:** `Ultralytics YOLO` (YOLOv8n / YOLO11n)
* **Xử lý ảnh & OCR:** `OpenCV` + `EasyOCR` (hỗ trợ biển 1 dòng & 2 dòng Việt Nam)
* **Cơ sở dữ liệu:** `SQLite` (`sqlite3`) + `Pandas`
* **Giao diện vận hành:** `Streamlit` + `Plotly` (mô phỏng barrier & chế độ Tự động / Bán tự động)

## 2. Cấu trúc thư mục & Phân công phụ trách

```text
smart-parking-alpr/
├── app.py                  # TV5: Giao diện Streamlit (3 tab)
├── core/
│   ├── __init__.py
│   ├── controller.py       # TV1: Bộ điều phối Vào/Ra (AUTO_OPEN / MANUAL_CONFIRM / DENY)
│   ├── detector.py         # TV2: YOLO nhận diện loại xe & cắt vùng biển số
│   ├── preprocess.py       # TV3: Tiền xử lý ảnh biển số (OpenCV)
│   ├── ocr.py              # TV3: EasyOCR đọc biển 1 dòng & 2 dòng
│   └── postprocess.py      # TV3: Chuẩn hóa Regex & sửa lỗi ký tự biển số VN
├── database/
│   ├── __init__.py
│   └── db.py               # TV4: SQLite, vé tháng, tính phí, tìm gần đúng, thống kê, CSV
├── models/                 # TV2: Đặt trọng số best_plate.pt tại đây
├── storage/captures/       # Lưu ảnh chụp xe vào/ra để đối chiếu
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

## 4. Hợp đồng giao tiếp (Interface Contract)

1. **`core/detector.py` (TV2):** `detect_vehicle_and_plate(image_bgr) -> dict`
   * Trả về: `vehicle_type`, `vehicle_conf`, `plate_crop`, `plate_bbox`, `plate_conf`, `annotated_image`.
2. **`core/ocr.py` (TV3):** `recognize_plate(plate_crop) -> dict`
   * Trả về: `raw_text`, `plate_number`, `ocr_conf`, `is_valid_format`, `line_type`, `processed_crop`.
3. **`database/db.py` (TV4):**
   * `init_db()`, `check_capacity(vehicle_type)`, `get_monthly_ticket(plate_number)`, `create_entry_session(...)`, `find_active_session(plate, fuzzy=True)`, `calculate_fee(session, exit_time)`, `complete_exit_session(...)`, `get_dashboard_stats()`, `export_history_csv(...)`.
4. **`core/controller.py` (TV1):**
   * `process_entry(image_bgr, auto_threshold=0.85)`, `process_exit(image_bgr, auto_threshold=0.85)`, `confirm_manual_entry(...)`, `confirm_manual_exit(...)`.

## 5. Quy tắc làm việc Git cho nhóm 5 người

* Không push trực tiếp lên nhánh `main`.
* Mỗi thành viên làm việc trên nhánh riêng đã tạo sẵn:
  * TV2: `feat/tv2-detector`
  * TV3: `feat/tv3-ocr`
  * TV4: `feat/tv4-db`
  * TV5: `feat/tv5-ui`
* Quy trình hằng tuần:
  1. `git checkout <nhánh-của-mình>`
  2. `git pull origin main` *(đồng bộ code mới nhất)*
  3. Code & test cục bộ → `git add .` → `git commit -m "feat(...): mô tả ngắn"`
  4. `git push origin <nhánh-của-mình>` → Tạo **Pull Request** trên GitHub để Trưởng nhóm (TV1) duyệt ghép vào `main`.
