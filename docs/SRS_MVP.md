# Tài liệu Luồng hệ thống, Đặc tả Yêu cầu (SRS) và Phạm vi MVP

> **Đề tài 20 (Hình thức 1 – Mức 3):** Xây dựng ứng dụng nhận diện biển số xe và phương tiện hỗ trợ tự động hóa quy trình quản lý bãi đỗ xe  
> **Phiên bản:** 1.0 (Khởi tạo Tuần 1 – Chốt chung cho 5 thành viên TV1–TV5)  
> **Ngôn ngữ & Nền tảng:** 100% Python (`Ultralytics YOLO`, `OpenCV`, `fast-plate-ocr` ONNX, `SQLite`, `Streamlit`, `Plotly`) — có đối chứng thực nghiệm với `EasyOCR`, hỗ trợ chạy **Offline 100%** khi bảo vệ.

---

## 1. Tổng quan & Mục tiêu

Hệ thống giải quyết bài toán kiểm soát phương tiện ra/vào tại bãi đỗ xe (ô tô và xe máy) theo mô hình **tự động kết hợp bán tự động (Human-in-the-loop)**:

* **Tự động (`AUTO_OPEN`):** Khi ảnh rõ, biển số khớp định dạng Việt Nam (1 dòng & 2 dòng), độ tin cậy đạt ngưỡng `config.AUTO_THRESHOLD` và thỏa mãn điều kiện chỗ trống/phiên gửi → hệ thống tự động lưu phiên, tính phí (nếu là làn ra) và kích hoạt mở barrier mô phỏng.
* **Bán tự động (`MANUAL_CONFIRM`):** Khi biển mờ, góc nghiêng gắt, không phát hiện được biển số (`plate_crop = None`), độ tin cậy dưới ngưỡng, hoặc biển số lúc ra lệch 1–2 ký tự so với lúc vào → hệ thống giữ barrier đóng, hiển thị cảnh báo, ảnh đối chiếu và gợi ý ứng viên gần đúng để nhân viên kiểm tra, chỉnh sửa nhanh và bấm xác nhận mở cổng (mọi thao tác đều ghi vào `system_logs`).
* **Từ chối (`DENY`):** Khi bãi hết chỗ theo loại xe tương ứng hoặc phát hiện biển số đã có phiên đang gửi trong bãi.

---

## 2. Luồng hệ thống (System Flow & Pipeline)

### 2.1. Sơ đồ luồng tổng thể (Mermaid)

```mermaid
flowchart TD
    A["Đầu vào từ app.py (TV5)<br/>Ảnh tĩnh / Video / Webcam"] --> B{"Loại đầu vào?"}
    B -- "Video" --> C["controller.process_video() (TV1)<br/>→ detector.select_best_frame() (TV2)"]
    B -- "Ảnh tĩnh / Webcam snapshot" --> D["BƯỚC 1: Phát hiện xe & biển số<br/>detector.detect_vehicle_and_plate() (TV2)"]
    C --> D

    D --> E{"Tìm thấy<br/>plate_crop?"}
    E -- "Không (None)" --> M["MANUAL_CONFIRM<br/>Giữ barrier đóng, nhân viên nhập/xác nhận tay"]
    E -- "Có" --> F["BƯỚC 2: Xử lý ảnh & OCR (TV3)<br/>preprocess → fast-plate-ocr ONNX (1-2 dòng) → normalize VN + make_plate_key()"]

    F --> G["BƯỚC 3: Điều phối nghiệp vụ<br/>controller.py (TV1) + db.py (TV4)<br/>Lưu ảnh storage/captures/YYYYMMDD/"]
    G --> H{"Làn Vào hay Làn Ra?"}

    H -- "Làn Vào (IN)" --> I{"Còn chỗ & chưa trùng<br/>trong bãi?"}
    I -- "Không" --> DENY["DENY<br/>Thông báo bãi đầy / xe đã trong bãi"]
    I -- "Có" --> J{"is_valid_format &<br/>conf >= AUTO_THRESHOLD?"}
    J -- "Đạt" --> AUTO_IN["AUTO_OPEN (Làn Vào)<br/>Lưu phiên + Mở barrier mô phỏng"]
    J -- "Không đạt" --> M

    H -- "Làn Ra (OUT)" --> K["Tìm phiên đang gửi bằng plate_key<br/>(khớp chính xác hoặc gợi ý lệch 1-2 ký tự)"]
    K --> L{"Khớp chính xác &<br/>conf >= AUTO_THRESHOLD?"}
    L -- "Đạt" --> AUTO_OUT["AUTO_OPEN (Làn Ra)<br/>Tính phí + Đối chiếu ảnh + Mở barrier"]
    L -- "Không đạt / lệch ký tự" --> M

    M --> LOG["Ghi nhật ký system_logs & cập nhật SQLite (TV4)<br/>Hiển thị kết quả trên 3 tab Streamlit (TV5)"]
    AUTO_IN --> LOG
    AUTO_OUT --> LOG
```

### 2.2. Luồng dữ liệu qua 4 bước & Điểm tiếp giáp giữa 5 thành viên

| Bước | Phụ trách | File mã nguồn | Dữ liệu đầu vào | Dữ liệu đầu ra |
| :-: | :-: | :--- | :--- | :--- |
| **0** | **TV5** | `app.py` | Thao tác người dùng (ảnh, video, webcam, bấm nút xác nhận tay) | Gọi `controller.py` (Tab 1) và `database/db.py` (Tab 2, 3) |
| **1** | **TV2** | `core/detector.py` | `image_bgr` (hoặc danh sách khung hình `frames` từ video) | `vehicle_type`, `vehicle_conf`, `plate_crop`, `plate_bbox`, `plate_conf`, `annotated_image` |
| **2** | **TV3** | `core/preprocess.py`<br>`core/ocr.py`<br>`core/postprocess.py` | `plate_crop` (ảnh cắt vùng biển số từ TV2) | `raw_text`, `plate_number` (`"29B1-123.45"`), `ocr_conf`, `is_valid_format`, `line_type`, `processed_crop` + hàm `make_plate_key()` (`"29B112345"`) |
| **3** | **TV1** | `core/controller.py`<br>`config.py` | Kết quả TV2 + TV3 + truy vấn từ TV4 | Quyết định `AUTO_OPEN` / `MANUAL_CONFIRM` / `DENY`, lưu ảnh vào `storage/captures/`, trạng thái barrier |
| **4** | **TV4** | `database/db.py` | `plate_key`, thông tin phiên, đường dẫn ảnh, vé tháng | Lưu/cập nhật `parking.db`, tính phí, tìm ứng viên gần đúng, thống kê & xuất file CSV |

> **Ghi chú riêng cho TV3 (Xử lý ảnh & OCR):**  
> TV3 nằm trọn ở **Bước 2**. TV3 **không cần** đụng vào CSDL hay giao diện — chỉ cần đảm bảo nhận đúng `plate_crop` (ảnh BGR cắt riêng biển số từ TV2), tiền xử lý chuẩn hóa kích thước bằng OpenCV, chạy `fast-plate-ocr` (`cct-s-v2-global-model`, ONNX) đọc chuẩn cả biển 1 dòng & 2 dòng, hậu xử lý theo Regex biển VN và trả về đúng `dict` chuẩn + hàm `make_plate_key()` để TV1 và TV4 gọi lại.

---

## 3. Đặc tả Yêu cầu Phần mềm (SRS)

### 3.1. Tác nhân sử dụng (Actors)
* **Nhân viên trực cổng bãi xe:** Vận hành Tab 1 (giám sát Làn Vào / Làn Ra, kiểm tra cảnh báo khi hệ thống chuyển chế độ Bán tự động, sửa nhanh biển số và bấm xác nhận mở cổng).
* **Quản trị viên bãi xe:** Vận hành Tab 2 & Tab 3 (theo dõi sức chứa chỗ trống, thêm/sửa/gia hạn/xóa vé tháng, tra cứu lịch sử, xem nhật ký hệ thống, xem biểu đồ doanh thu và xuất file CSV).

### 3.2. Yêu cầu chức năng (Functional Requirements)

#### Nhóm FR1 — Phát hiện phương tiện & biển số (TV2)
* **FR1.1:** Phát hiện và ánh xạ loại phương tiện về đúng 3 nhãn chuẩn: `motorcycle → "motorbike"`; `car / bus / truck → "car"`; còn lại → `"unknown"`.
* **FR1.2:** Phát hiện tọa độ khung biển số Việt Nam (1 dòng & 2 dòng) bằng trọng số `models/best_plate.pt`, cắt `plate_crop` có đệm biên (`padding`) để không mất nét ký tự và vẽ khung lên `annotated_image`.
* **FR1.3:** Hỗ trợ chọn khung hình tốt nhất (`select_best_frame`) khi đầu vào là video (lấy mẫu 3–5 fps, chọn khung có `plate_conf` cao, ảnh nét theo phương sai Laplacian, ưu tiên xe gần camera nhất).

#### Nhóm FR2 — Tiền xử lý ảnh, OCR & chuẩn hóa biển số VN (TV3)
* **FR2.1:** Tiền xử lý `plate_crop` bằng OpenCV: chuẩn hóa kích thước (`MIN_HEIGHT_PX` – `MAX_HEIGHT_PX`), giữ ảnh màu BGR/RGB sạch cho `fast-plate-ocr` (tùy chọn nắn nghiêng *deskew* khi cần).
* **FR2.2:** Đọc ký tự bằng **`fast-plate-ocr`** (`cct-s-v2-global-model`, kiến trúc CCT chạy trên ONNX Runtime, hỗ trợ trực tiếp cả **biển 1 dòng** và **biển 2 dòng**); lưu lại kết quả thử nghiệm **EasyOCR** ở Tuần 1 làm mốc đối chứng Baseline cho Chương 4.3.
* **FR2.3:** Chuẩn hóa chuỗi đọc được theo quy chuẩn biển số VN (Regex + tự sửa cặp ký tự dễ nhầm theo vị trí chữ/số: `O↔0`, `I↔1`, `B↔8`, `S↔5`, `Z↔2`, loại trừ chữ `I/O/Q` ở vị trí seri thứ 4), tính điểm tin cậy `ocr_conf` trung bình các ký tự hợp lệ và cờ `is_valid_format`.
* **FR2.4:** Cung cấp hàm dùng chung `make_plate_key(plate_number)` chuyển `"29B1-123.45"` → `"29B112345"` cho TV1 và TV4.

#### Nhóm FR3 — Điều phối Vào/Ra & Tự động hóa (TV1)
* **FR3.1:** Xử lý Làn Vào (`process_entry`): lưu ảnh vào `storage/captures/YYYYMMDD/IN_{timestamp}.jpg`, kiểm tra chỗ trống & trùng xe, kiểm tra vé tháng, trả về `AUTO_OPEN` / `MANUAL_CONFIRM` / `DENY`.
* **FR3.2:** Xử lý Làn Ra (`process_exit`): lưu ảnh `OUT_{timestamp}.jpg`, tìm phiên đang gửi bằng `plate_key` (khớp chính xác hoặc gợi ý danh sách `candidates` lệch 1–2 ký tự), tính thời gian gửi & cước phí, trả về quyết định và ảnh vào/ra để đối chiếu.
* **FR3.3:** Hỗ trợ xác nhận thủ công (`confirm_manual_entry`, `confirm_manual_exit`) khi ở chế độ Bán tự động và ghi lại vào `system_logs`.
* **FR3.4:** Xử lý video (`process_video`) thông qua `detector.select_best_frame()`; nếu `plate_crop is None` luôn chuyển về `MANUAL_CONFIRM`.

#### Nhóm FR4 — Cơ sở dữ liệu & Nghiệp vụ bãi đỗ (TV4)
* **FR4.1:** Quản lý 4 bảng SQLite (`parking_sessions`, `monthly_tickets`, `pricing_rules`, `system_logs`); lưu cả `plate_number` (hiển thị) và `plate_key` (index tra cứu).
* **FR4.2:** Kiểm tra sức chứa riêng cho `car` và `motorbike`; tự động cập nhật chỗ trống khi xe vào/ra.
* **FR4.3:** Quản lý CRUD & gia hạn vé tháng (`add/update/renew/delete/list_monthly_tickets`).
* **FR4.4:** Đối khớp phiên đang gửi (`find_active_session` và `find_candidate_sessions` dùng khoảng cách Levenshtein $\le 2$ trên `plate_key`).
* **FR4.5:** Tính phí gửi xe theo vé tháng / vé lượt / theo giờ (`calculate_fee`).
* **FR4.6:** Ghi/đọc nhật ký (`write_log`, `get_logs`), tra cứu lịch sử có bộ lọc (`query_history`), thống kê dashboard (`get_dashboard_stats`) và xuất báo cáo `CSV` UTF-8 BOM mở chuẩn trên Excel (`export_history_csv`).

#### Nhóm FR5 — Giao diện vận hành Streamlit (TV5)
* **FR5.1 – Tab 1 (Điều hành Vào/Ra):** Nhận ảnh tĩnh, file video hoặc ảnh chụp từ webcam; hiển thị ảnh gắn khung, ảnh cắt biển số, loại xe, biển số, độ tin cậy, trạng thái Barrier mô phỏng (ĐÓNG/MỞ); hiển thị ô sửa tay & nút xác nhận khi `MANUAL_CONFIRM`; Làn Ra hiển thị song song Ảnh lúc vào – Ảnh lúc ra + tiền phí.
* **FR5.2 – Tab 2 (Quản lý Bãi & Vé tháng):** Thẻ số chỗ trống theo loại xe, danh sách xe đang gửi (có tìm kiếm), giao diện thêm/sửa/gia hạn/xóa vé tháng.
* **FR5.3 – Tab 3 (Lịch sử & Thống kê):** Bộ lọc lịch sử theo biển số/ngày/chế độ, biểu đồ lưu lượng & doanh thu (Plotly), bảng `system_logs` và nút tải CSV.
* **FR5.4:** `app.py` chỉ gọi hàm qua `core/controller.py` và `database/db.py`, **không** viết câu lệnh SQL trực tiếp.

### 3.3. Yêu cầu phi chức năng (Non-Functional Requirements)
* **NFR1 – Hiệu năng:** Chạy được trên CPU laptop thông thường; bước OCR với `fast-plate-ocr` đạt thực tế `~40–65 ms/ảnh` (vượt xa mục tiêu `< 0.5–1.0 giây/ảnh`); xử lý video lấy mẫu `3–5 fps` để tránh treo giao diện.
* **NFR2 – Độ chính xác:** Detection đạt `mAP@0.5 >= 0.90` trên tập validation; ngưỡng `AUTO_THRESHOLD` được TV3 hiệu chỉnh ở Tuần 4 sao cho tỷ lệ mở cổng sai $\le 1\text{--}2\%$.
* **NFR3 – Chạy Offline 100%:** Toàn bộ trọng số (`models/yolov8n.pt`, `models/best_plate.pt`, cùng model ONNX `cct_s_v2_global.onnx` ~5 MB đã cache sẵn) hoạt động cục bộ trước buổi bảo vệ không cần Internet.
* **NFR4 – Tính nhất quán dữ liệu:** Chỉ dùng 3 giá trị loại xe `"car" | "motorbike" | "unknown"`; mọi truy vấn biển số trong DB dùng `plate_key`.
* **NFR5 – Quản lý mã nguồn:** Không ai commit trực tiếp lên `main`; mọi thay đổi đi qua nhánh riêng (`feat/tv1-controller` .. `feat/tv5-ui`) và Pull Request (PR của TV1 do một thành viên khác review chéo).

### 3.4. Quy ước kỹ thuật dùng chung
* **Ngưỡng tự động:** Đặt tập trung tại `config.py` (`AUTO_THRESHOLD = 0.85`), tuyệt đối không hard-code rải rác.
* **Đường dẫn ảnh chụp:** `storage/captures/YYYYMMDD/{IN|OUT}_{timestamp}.jpg`, do `controller.py` (TV1) lưu trước khi gọi DB.
* **Lưu ý Streamlit (Webcam vs Video):** `st.camera_input` trên Streamlit trả về **1 ảnh chụp tĩnh** → đưa thẳng vào `process_entry` / `process_exit`; còn `st.file_uploader` nhận **file video** → lưu file tạm rồi đưa vào `controller.process_video(temp_path, lane)`.

---

## 4. Phạm vi MVP (Mốc M3 — Cuối Tuần 3) & Lộ trình M1–M5

### 4.1. Phân tách MVP (Mốc M3) vs. Hoàn thiện (Mốc M4–M5)

| Hạng mục | BẮT BUỘC có ở MVP (Cuối Tuần 3 – M3) | Hoàn thiện ở Tuần 4–5 (M4–M5) |
| :--- | :--- | :--- |
| **Detection (TV2)** | Nhận diện được `car`/`motorbike`, cắt được `plate_crop` ổn định trên ảnh rõ; có bản đầu `select_best_frame()`. | Chạy đánh giá chính thức trên tập test, xuất biểu đồ `mAP`, P-R curve, Loss, phân tích lỗi (Mục 4.2 & 4.5). |
| **OCR (TV3)** | Tiền xử lý + `fast-plate-ocr` đọc đúng biển VN **1 dòng & 2 dòng** trên ảnh rõ, trả về `plate_number`, `plate_key`, `ocr_conf`, `is_valid_format`. | Test trên 100–200 ảnh đa điều kiện (mờ, nghiêng, tối), bảng đối chứng **EasyOCR vs `fast-plate-ocr`**, đường cong hiệu chỉnh `AUTO_THRESHOLD`, so sánh trước/sau hậu xử lý (Mục 4.3 & 4.5). |
| **Controller (TV1)** | Chạy thông luồng Vào → Lưu bãi → Ra → Đối chiếu & tính phí; hoạt động đủ `AUTO_OPEN`, `MANUAL_CONFIRM`, `DENY`. | Chạy `scripts/eval_e2e.py` trên $\ge 50$ cặp vào/ra lấy số liệu Mục 4.6; cập nhật `AUTO_THRESHOLD` cuối cùng. |
| **Database (TV4)** | Đủ 4 bảng SQLite, lưu/tìm phiên theo `plate_key`, tính phí, quản lý vé tháng, ghi log. | Xử lý triệt để ca biên, tạo dữ liệu mẫu 7 ngày sạch đẹp cho biểu đồ, kiểm tra xuất CSV mở chuẩn Excel. |
| **UI & QA (TV5)** | Giao diện 3 tab chạy End-to-End được với AI thật (ảnh tĩnh + webcam/video), sửa tay được ở chế độ bán tự động. | Chạy đủ 10–12 Test cases (Pass 100% ca trọng yếu), chụp ảnh sắc nét Mục 4.4, làm Slide & quay video demo dự phòng. |

### 4.2. Tiêu chí nghiệm thu bản MVP (Chủ nhật Tuần 3)
1. Tải 1 ảnh xe máy (biển 2 dòng) và 1 ảnh ô tô (biển 1 dòng) vào **Làn Vào** → hệ thống nhận đúng loại xe, đọc đúng biển, lưu ảnh vào `storage/captures/` và ghi phiên vào `parking.db`.
2. Tải ảnh 2 xe đó vào **Làn Ra** → hệ thống tìm lại đúng phiên, hiển thị ảnh lúc vào và lúc ra song song, tính đúng cước phí và cập nhật lại số chỗ trống.
3. Tải 1 ảnh biển mờ/bị che → hệ thống **không** tự mở cổng mà chuyển sang `MANUAL_CONFIRM`, cho phép sửa tay biển số và bấm xác nhận mở barrier (có ghi vào `system_logs`).
4. Ứng dụng chạy hoàn toàn không crash trên nhánh `main`.

---

## 5. Tóm tắt Hợp đồng giao tiếp (Interface Contract)

* **`config.py` (TV1):** `AUTO_THRESHOLD`, `PLATE_MODEL_PATH`, `COCO_MODEL_PATH`, `OCR_MODEL_NAME`, `OCR_MODEL_DIR`, `DB_PATH`, `CAPTURES_DIR`, `VALID_VEHICLE_TYPES`.
* **`core/detector.py` (TV2):**
  * `detect_vehicle_and_plate(image_bgr) -> dict`
  * `select_best_frame(frames) -> tuple[np.ndarray, dict]`
* **`core/preprocess.py`, `core/ocr.py`, `core/postprocess.py` (TV3):**
  * `preprocess_plate(plate_crop) -> np.ndarray`
  * `recognize_plate(plate_crop) -> dict`
  * `normalize_vn_plate(raw_text) -> tuple[str, bool]`
  * `make_plate_key(plate_number) -> str`
* **`database/db.py` (TV4):**
  * `init_db()`, `check_capacity(vehicle_type)`, `get_monthly_ticket(plate_number)`
  * `create_entry_session(...)`, `find_active_session(plate, fuzzy=True)`, `find_candidate_sessions(plate, max_dist=2)`
  * `calculate_fee(session, exit_time)`, `complete_exit_session(...)`
  * `add/update/renew/delete/list_monthly_tickets(...)`, `list_active_sessions(keyword="")`
  * `query_history(...)`, `get_dashboard_stats()`, `export_history_csv(...)`, `write_log(...)`, `get_logs(limit=200)`
* **`core/controller.py` (TV1):**
  * `process_entry(image_bgr, auto_threshold=config.AUTO_THRESHOLD) -> dict`
  * `process_exit(image_bgr, auto_threshold=config.AUTO_THRESHOLD) -> dict`
  * `process_video(source, lane="IN") -> dict`
  * `confirm_manual_entry(...) -> dict`, `confirm_manual_exit(...) -> dict`
