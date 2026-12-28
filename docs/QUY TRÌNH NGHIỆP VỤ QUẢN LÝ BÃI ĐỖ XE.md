# QUY TRÌNH NGHIỆP VỤ QUẢN LÝ BÃI ĐỖ XE

## 1. Quy ước dữ liệu & thuộc tính

* **Biển số kép:** Mọi phiên gửi xe và vé tháng đều lưu đồng thời chuỗi biển số gốc và biển số đã chuẩn hóa.
* **Loại phương tiện:** Xe máy, ô tô, chưa xác định.
* **Chế độ vận hành:** Mỗi lượt vào/ra ghi nhận chế độ “tự động” hoặc “bán tự động”.
* **Trạng thái:** Ghi nhận trạng thái xe đã vào bãi hoặc đã rời bãi.
* **Truy vết ảnh & độ tin cậy:** Mỗi phiên lưu đường dẫn ảnh chụp lúc vào, ảnh chụp lúc ra, và xác định độ tin cậy nhận diện biển số.
* **Nhật ký hệ thống:** Mọi sự kiện đóng/mở barrier, cảnh báo ngoại lệ và thao tác sửa tay của nhân viên đều được ghi lại nhật ký.

---

## 2. Quy trình nghiệp vụ Làn vào

1. Tiếp nhận phương tiện & nhận diện tự động.
2. Phân luồng chế độ xử lý.
3. Kiểm tra sức chứa bãi đỗ.
4. Kiểm tra chống ghi trùng xe đang ở trong bãi.
5. Kiểm tra hiệu lực vé tháng.
6. Xác định quy tắc bảng giá, tạo phiên gửi & mở barrier.

---

## 3. Quy trình nghiệp vụ Làn ra

1. Tiếp nhận phương tiện & nhận diện.
2. Đối khớp phiên gửi đang hoạt động:
   * Trường hợp khớp chính xác.
   * Trường hợp khớp gần đúng.
   * Trường hợp không tìm thấy phiên gửi xe.
3. Tính phí gửi xe.
4. Hoàn tất phiên, giải phóng chỗ & mở barrier.

---

## 4. Nghiệp vụ quản trị, thống kê & xuất báo cáo

* **Quản lý vé tháng:** Quản trị viên có thể tạo, kiểm tra, chỉnh sửa, xóa, gia hạn thẻ tháng.
* **Tra cứu vận hành và lịch sử hệ thống.**
* **Thống kê.**
* **Xuất báo cáo CSV và Nhật ký.**

---

## 5. ERD (Sơ đồ thực thể kết hợp)

```mermaid
erDiagram
    pricing_rules ||--o{ parking_sessions : "pricing_rule_id"
    monthly_tickets ||--o{ parking_sessions : "ticket_id"

    pricing_rules {
        int pricing_rule_id PK
        varchar vehicle_type
        varchar pricing_type
        float base_hours
        int base_fee
        int extra_hour_fee
        int night_surcharge
        int night_start_hour
        int night_end_hour
        text description
        datetime updated_at
    }

    parking_sessions {
        int parking_sessions_id PK
        varchar plate_number
        varchar plate_key
        varchar vehicle_type
        datetime entry_time
        datetime exit_time
        text entry_img_path
        text exit_img_path
        int fee
        varchar entry_mode
        varchar exit_mode
        varchar mode
        float ocr_conf
        boolean is_monthly
        int pricing_rule_id FK
        int ticket_id FK
        varchar status
        datetime created_at
        datetime updated_at
    }

    monthly_tickets {
        int ticket_id PK
        varchar plate_number
        varchar plate_key
        varchar vehicle_type
        varchar owner
        date start_date
        date end_date
        varchar status
        datetime created_at
        datetime updated_at
    }

    system_logs {
        int ID PK
        datetime event_time
        varchar event_type
        text message
        varchar plate_number
        varchar plate_key
        varchar user
    }
```

---

## 6. Sơ đồ Use Case

```mermaid
flowchart LR
    %% Tác nhân
    Guard(["Bảo vệ"])
    Admin(["Admin"])
    Admin -.->|"kế thừa"| Guard

    subgraph System ["Hệ thống quản lý bãi đỗ xe thông minh"]
        direction TB

        UC_Compare(["Đối chiếu ảnh và thông tin xe"])
        UC_Manual(["Nhập/sửa biển số thủ công"])

        subgraph Auto ["Hệ thống tự động nghiệp vụ bãi đỗ xe"]
            direction TB
            UC_Out(["Xử lý xe ra bãi"])
            UC_In(["Xử lý xe vào bãi"])

            UC_Match(["Đối chiếu phiên gửi"])
            UC_Fee(["Tính phí gửi xe"])
            UC_Barrier(["Điều khiển Barrier & ghi nhật ký"])
            UC_Recog(["Nhận diện biển số và loại xe"])
            UC_Cap(["Kiểm tra sức chứa"])
            UC_MonthlyCheck(["Kiểm tra hiệu lực vé tháng"])
        end

        UC_TicketMgmt(["Quản lý vé tháng"])
        UC_TicketList(["Xem danh sách vé tháng"])
        UC_History(["Tra cứu xe và lịch sử"])
        UC_Stats(["Xem thống kê"])
        UC_Logs(["Xem nhật ký hệ thống"])
        UC_Export(["Xuất báo cáo CSV"])
    end

    %% Liên kết tác nhân
    Guard --> UC_Compare
    Guard --> UC_Manual
    Guard --> UC_Out
    Guard --> UC_In
    Guard --> UC_TicketList
    Guard --> UC_History
    Guard --> UC_Stats

    Admin --> UC_TicketMgmt
    Admin --> UC_Logs
    Admin --> UC_Export

    %% Quan hệ include
    UC_Out -.->|"include"| UC_Match
    UC_Out -.->|"include"| UC_Fee
    UC_Out -.->|"include"| UC_Barrier
    UC_Out -.->|"include"| UC_Recog

    UC_In -.->|"include"| UC_Barrier
    UC_In -.->|"include"| UC_Recog
    UC_In -.->|"include"| UC_Cap
    UC_In -.->|"include"| UC_MonthlyCheck

    %% Quan hệ extend
    UC_Compare -.->|"extend"| UC_Out
    UC_Manual -.->|"extend"| UC_Out
    UC_Manual -.->|"extend"| UC_In
```