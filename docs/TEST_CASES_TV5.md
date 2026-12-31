
Ngày cập nhật: 2026-12-31

| Mã TC | Tên kịch bản | Tiền điều kiện | Các bước thực hiện | Dữ liệu đầu vào (file trong samples/) | Kết quả mong đợi | Kết quả thực tế | Pass/Fail | Ghi chú |
|---|---|---|---|---|---|---|---|---|
| TC01 | Làn Vào tự động, biển 1 dòng rõ | App chạy; bãi còn chỗ; model và backend TV1-TV4 hoàn thiện; samples có ảnh hợp lệ | 1. Mở Tab 1. 2. Chọn Làn Vào, Tải ảnh. 3. Tải ảnh. 4. Nhấn Nhận diện. 5. Kiểm tra biển, loại xe, barrier, ảnh và phiên. | `samples/<car-1-line>.jpg` (chưa có); biển 51F-123.45; car | AUTO_OPEN; plate_number hiển thị; loại car; barrier MỞ; lưu phiên và ảnh vào storage/captures/. | Chưa test — thiếu ảnh mẫu và backend TV1-TV4 chưa hoàn thiện. | Chưa test | Cần quan sát app và CSDL thật. |
| TC02 | Làn Vào tự động, biển 2 dòng xe máy | App chạy; bãi còn chỗ; model và backend hoàn thiện | 1. Chọn Làn Vào. 2. Tải ảnh xe máy. 3. Nhấn Nhận diện. 4. Kiểm tra loại xe, biển 2 dòng và barrier. | `samples/<motorbike-2-line>.jpg` (chưa có); biển 59-X1 123.45; motorbike | AUTO_OPEN; loại motorbike; đọc đúng biển 2 dòng; barrier MỞ; lưu phiên. | Chưa test — thiếu ảnh mẫu và backend TV1-TV4 chưa hoàn thiện. | Chưa test | |
| TC03 | Làn Ra tự động, đối chiếu đúng phiên | Có phiên đang gửi; ảnh ra cùng xe; backend TV1-TV4 hoàn thiện | 1. Chọn Làn Ra. 2. Tải ảnh ra. 3. Nhấn Nhận diện. 4. Kiểm tra matched_session, ảnh vào/ra, thời gian, phí và barrier. | `samples/<exit-same-car>.jpg` (chưa có); biển 51F-123.45; session đang gửi | Tìm đúng phiên; hiện ảnh vào và ra song song; duration/fee đúng; barrier MỞ; cập nhật phiên. | Chưa test — thiếu ảnh mẫu và backend TV1-TV4 chưa hoàn thiện. | Chưa test | Không ghi số liệu giả. |
| TC04 | Bán tự động sửa biển mờ + ghi chú | Có ảnh mờ; backend xác nhận thủ công hoàn thiện | 1. Chọn Làn Vào. 2. Tải ảnh mờ. 3. Nhấn Nhận diện. 4. Kiểm tra MANUAL_CONFIRM. 5. Sửa biển, loại xe, ghi chú. 6. Xác nhận. 7. Kiểm tra log/barrier. | `samples/<blurred-plate>.jpg` (chưa có); biển 51F-123.45; car; ghi chú "Nhân viên kiểm tra tay" | Không tự mở; form sửa tay hiện; xác nhận gọi confirm_manual_entry; barrier MỞ; system_logs có ghi nhận. | Chưa test — thiếu ảnh mẫu và backend TV1-TV4 chưa hoàn thiện. | Chưa test | |
| TC05 | Không phát hiện biển hoặc video không có khung | Có ảnh blank và video không có biển; backend hoàn thiện | 1. Làn Vào Tải ảnh blank, Nhận diện. 2. Làn Vào Video, tải video, Nhận diện. 3. Kiểm tra UI và form. | `samples/<blank>.jpg` (chưa có); `samples/<no-plate>.mp4` (chưa có) | plate_crop/annotated None được xử lý; UI không crash; báo rõ; chuyển MANUAL_CONFIRM; form xác nhận tay hiện. | Chưa test — thiếu ảnh/video mẫu và backend TV1-TV4 chưa hoàn thiện. | Chưa test | |
| TC06 | Làn Ra lệch 1 ký tự, chọn ứng viên | Có phiên đang gửi; ảnh ra đọc lệch 1 ký tự; controller trả candidates | 1. Chọn Làn Ra. 2. Tải ảnh. 3. Nhấn Nhận diện. 4. Kiểm tra candidates/matched_session. 5. Chọn ứng viên. 6. Xác nhận. | `samples/<exit-one-char-off>.jpg` (chưa có); đọc 51F-123.46; thật 51F-123.45 | Hiện candidates và exact_match; chọn ứng viên điền plate/session_id; xác nhận đúng session. | Chưa test — thiếu ảnh mẫu và backend TV1-TV4 chưa hoàn thiện. | Chưa test | |
| TC07 | Xe vé tháng vào/ra | Có vé tháng còn hạn; backend hoàn thiện | 1. Thêm vé tháng. 2. Tải ảnh vào, Nhận diện. 3. Tải ảnh ra cùng biển, Nhận diện. 4. Kiểm tra trạng thái vé và phí. | `samples/<monthly-entry>.jpg`, `samples/<monthly-exit>.jpg` (chưa có); biển 51F-123.45; vé còn hạn | Xe vào/ra đúng; trạng thái vé tháng hiện; phí ra 0 đồng; không tính vé lượt. | Chưa test — thiếu ảnh mẫu và backend TV1-TV4 chưa hoàn thiện. | Chưa test | |
| TC08 | Xe vào trùng đã có trong bãi | Đã có phiên đang gửi của biển test | 1. Chọn Làn Vào. 2. Tải ảnh cùng biển. 3. Nhận diện. 4. Kiểm tra quyết định. | `samples/<duplicate-entry>.jpg` (chưa có); biển 51F-123.45; phiên đang gửi tồn tại | DENY; thông báo xe đã có trong bãi; không tạo phiên trùng; barrier ĐÓNG. | Chưa test — thiếu ảnh mẫu và backend TV1-TV4 chưa hoàn thiện. | Chưa test | |
| TC09 | Bãi đầy | used == max_cap cho loại xe test; backend hoàn thiện | 1. Chọn Làn Vào. 2. Tải ảnh xe mới. 3. Nhận diện. 4. Kiểm tra thông báo và barrier. | `samples/<full-capacity-car>.jpg` (chưa có); biển mới 30A-999.99; car; used=max_cap | DENY; thông báo bãi đầy; không tạo phiên; barrier ĐÓNG. | Chưa test — thiếu ảnh mẫu và backend TV1-TV4 chưa hoàn thiện. | Chưa test | |
| TC10 | CRUD vé tháng | Backend CRUD TV4 hoàn thiện; có ticket_id test | 1. Tab 2 Thêm vé. 2. Kiểm tra bảng. 3. Sửa. 4. Gia hạn. 5. Xóa có xác nhận. 6. Kiểm tra sau mỗi bước. | Vé 51F-123.45; owner Nguyễn Văn A; ngày hợp lệ; gia hạn 1 tháng; ticket_id tồn tại | Thêm/sửa/gia hạn/xóa đúng ticket_id; bảng cập nhật; xóa không chạy khi chưa tick xác nhận. | Chưa test — backend TV4 chưa hoàn thiện. | Chưa test | |
| TC11 | Lọc lịch sử theo biển/ngày/chế độ | Có lịch sử nhiều biển/ngày/mode/loại xe | 1. Tab 3 nhập biển. 2. Chọn khoảng ngày. 3. Chọn mode. 4. Chọn loại xe. 5. Kiểm tra bảng và biểu đồ. | Biển 51F-123.45; ngày 2026-12-01 đến 2026-12-27; mode AUTO_OPEN; car | query_history nhận bộ lọc; bảng/biểu đồ chỉ còn dữ liệu phù hợp. | Chưa test — thiếu dữ liệu lịch sử/backend TV4. | Chưa test | |
| TC12 | Xuất CSV UTF-8 BOM mở Excel | Có lịch sử; backend export hoàn thiện | 1. Tab 3. 2. Chọn khoảng ngày. 3. Nhấn Tải lịch sử CSV. 4. Lưu. 5. Mở Excel. 6. Kiểm tra tiếng Việt. | `lich_su_bai_do.csv`; dữ liệu có tiếng Việt; khoảng ngày hợp lệ | File đúng tên; UTF-8 BOM; Excel mở không lỗi font; dữ liệu đúng. | Chưa test — backend TV4 chưa hoàn thiện. | Chưa test | |

## Quy trình hồi quy sau mỗi lần merge vào main

1. `git pull origin main`.
2. Chạy `python -m pytest tests -q`.
3. Nếu pytest chưa có, chạy `python tests/test_ui_smoke.py` và ghi rõ kết quả.
4. Chạy `streamlit run app.py`.
5. Thử lại 4 tiêu chí MVP:
   - ảnh xe máy biển 2 dòng và ô tô biển 1 dòng vào Làn Vào;
   - hai ảnh đó ra Làn Ra, kiểm tra ảnh vào/ra, phí, số chỗ trống;
   - ảnh biển mờ/bị che chuyển MANUAL_CONFIRM, sửa tay và xác nhận;
   - ứng dụng không crash.
6. Ghi kết quả thực tế và Pass/Fail vào test case tương ứng.
7. Nếu có lỗi, báo nhóm với file, hàm và hiện tượng; không tự sửa code TV1-TV4.
