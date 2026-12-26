# TV4 — Thiết kế Nghiệp vụ, Sơ đồ Use-Case & Cơ sở dữ liệu (Mốc M1 – Tuần 1)

> Tài liệu sản phẩm Tuần 1 của **TV4 (Cơ sở dữ liệu & Nghiệp vụ bãi đỗ xe)**, dùng làm cơ sở cài đặt `database/db.py` (Tuần 2) và đưa trực tiếp vào **Chương 3.2, 3.3, 3.4** của báo cáo tiểu luận.

---

## 1. Sơ đồ Use-Case tổng quát

```mermaid
flowchart LR
    Staff(["Nhân viên trực cổng"])
    Admin(["Quản trị viên bãi xe"])

    subgraph SYS["Hệ thống Quản lý Bãi đỗ xe Thông minh (Smart Parking ALPR)"]
        UC1["UC1: Xử lý xe vào bãi (Làn Vào)<br/>Tự động / Bán tự động"]
        UC2["UC2: Xử lý xe ra bãi & tính phí (Làn Ra)<br/>Đối chiếu ảnh + Tìm gần đúng"]
        UC3["UC3: Xác nhận / Sửa biển số thủ công<br/>(khi độ tin cậy thấp hoặc lệch ký tự)"]
        UC4["UC4: Xem tình trạng chỗ trống & xe đang gửi"]
        UC5["UC5: Quản lý vé tháng (Thêm/Sửa/Gia hạn/Xóa)"]
        UC6["UC6: Tra cứu lịch sử, xem nhật ký & thống kê"]
        UC7["UC7: Xuất báo cáo lịch sử ra file CSV"]
    end

    Staff --> UC1
    Staff --> UC2
    Staff --> UC3
    Staff --> UC4

    Admin --> UC4
    Admin --> UC5
    Admin --> UC6
    Admin --> UC7
```

---

## 2. Quy trình nghiệp vụ Làn Vào & Làn Ra (Activity Flow)

### 2.1. Làn Vào (Check-in)
1. Nhận kết quả AI (`vehicle_type`, `plate_number`, `plate_key`, `ocr_conf`, `is_valid_format`) và ảnh đã lưu tại `storage/captures/YYYYMMDD/IN_*.jpg`.
2. Kiểm tra `check_capacity(vehicle_type)` từ `pricing_rules` & số phiên `status = 'IN'` → nếu hết chỗ: trả về **`DENY`** + ghi `system_logs`.
3. Kiểm tra trùng biển (`find_active_session(plate_key, fuzzy=False)`) → nếu xe đã có phiên `IN`: trả về **`DENY`** + ghi `system_logs`.
4. Kiểm tra vé tháng (`get_monthly_ticket(plate_key)`) → gắn cờ `is_monthly` và `ticket_id` (nếu còn hạn).
5. Nếu `is_valid_format == True` và độ tin cậy $\ge$ `config.AUTO_THRESHOLD`: tạo phiên `entry_mode = 'AUTO'`, mở barrier (**`AUTO_OPEN`**); ngược lại giữ barrier đóng (**`MANUAL_CONFIRM`**) chờ nhân viên xác nhận/sửa tay.

### 2.2. Làn Ra (Check-out)
1. Nhận kết quả AI tại Làn Ra và lưu ảnh `OUT_*.jpg`.
2. Tra cứu phiên đang gửi bằng `plate_key`:
   * **Khớp chính xác (`exact_match = True`):** Tính thời gian gửi & `calculate_fee(session, exit_time)` (vé tháng miễn phí theo chính sách; vé lượt tính theo `pricing_rules`). Nếu độ tin cậy $\ge$ `AUTO_THRESHOLD` → cập nhật `status = 'OUT'`, mở barrier (**`AUTO_OPEN`**).
   * **Không khớp chính xác:** Gọi `find_candidate_sessions(plate_key, max_dist=2)` (Levenshtein $\le 2$) trả danh sách ứng viên + ảnh lúc vào → chuyển **`MANUAL_CONFIRM`** để nhân viên đối chiếu ảnh Vào–Ra và bấm xác nhận ra bãi.

---

## 3. Sơ đồ Thực thể Kết hợp (ERD — 4 bảng SQLite)

```mermaid
erDiagram
    pricing_rules {
        INTEGER id PK
        TEXT vehicle_type UK "car | motorbike | unknown"
        TEXT billing_mode "per_hour | per_turn"
        INTEGER unit_price "VND"
        INTEGER overnight_price "VND"
        INTEGER max_capacity
        TEXT updated_at "ISO-8601"
    }

    monthly_tickets {
        INTEGER id PK
        TEXT plate_number "vd: 29B1-123.45"
        TEXT plate_key UK "vd: 29B112345 (indexed)"
        TEXT vehicle_type "car | motorbike | unknown"
        TEXT owner
        TEXT start_date "YYYY-MM-DD"
        TEXT end_date "YYYY-MM-DD"
        INTEGER is_active "0 | 1"
        TEXT created_at "ISO-8601"
    }

    parking_sessions {
        INTEGER id PK
        TEXT plate_number
        TEXT plate_key "indexed"
        TEXT vehicle_type "car | motorbike | unknown"
        TEXT entry_time "ISO-8601"
        TEXT exit_time "ISO-8601 (nullable)"
        TEXT entry_image_path
        TEXT exit_image_path
        TEXT entry_mode "AUTO | MANUAL"
        TEXT exit_mode "AUTO | MANUAL (nullable)"
        REAL ocr_conf
        INTEGER is_monthly "0 | 1"
        INTEGER ticket_id FK "nullable -> monthly_tickets.id"
        INTEGER fee "VND"
        TEXT status "IN | OUT (indexed)"
    }

    system_logs {
        INTEGER id PK
        TEXT timestamp "ISO-8601 (indexed)"
        TEXT event_type "AUTO_OPEN | MANUAL_CONFIRM | DENY | TICKET | SYSTEM"
        TEXT plate_key "nullable"
        TEXT message
        TEXT user "staff | admin | system"
    }

    monthly_tickets ||--o{ parking_sessions : "applies_to (ticket_id)"
    pricing_rules ||--o{ parking_sessions : "rates_by (vehicle_type)"
```

---

## 4. Đặc tả chi tiết 4 bảng & Bảng giá mặc định

### 4.1. Bảng giá & sức chứa mặc định (khởi tạo tự động bởi `init_db()`)

| `vehicle_type` | `billing_mode` | `unit_price` | `overnight_price` | `max_capacity` |
| :--- | :--- | ---: | ---: | ---: |
| `car` *(Ô tô)* | `per_hour` | 20.000 đ/giờ | 50.000 đ | 30 chỗ |
| `motorbike` *(Xe máy)* | `per_turn` | 5.000 đ/lượt | 10.000 đ | 100 chỗ |

### 4.2. Quy ước ràng buộc & chỉ mục (Indexes)
* **Khóa biển số chuẩn hóa:** Cả `parking_sessions` và `monthly_tickets` đều lưu song song `plate_number` (hiển thị đẹp trên giao diện) và `plate_key` (đã loại dấu `-`, `.`, khoảng trắng bằng `make_plate_key()` của TV3) để đánh chỉ mục và tìm gần đúng Levenshtein không bị lệch dấu.
* **Ràng buộc giá trị (`CHECK`):** `vehicle_type` chỉ nhận `'car' | 'motorbike' | 'unknown'`; `status` chỉ nhận `'IN' | 'OUT'`; `entry_mode` / `exit_mode` chỉ nhận `'AUTO' | 'MANUAL'`; `fee >= 0`.
* **4 chỉ mục tạo sẵn:** `idx_sessions_plate_key`, `idx_sessions_status`, `idx_tickets_plate_key`, `idx_logs_timestamp`.
