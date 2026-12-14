"""TV5: Giao diện Web nội bộ quản lý bãi đỗ xe bằng Streamlit."""

import streamlit as st

st.set_page_config(
    page_title="Smart Parking ALPR — Đề tài 20",
    page_icon="🚗",
    layout="wide",
)

st.title("Hệ thống Nhận diện Biển số & Quản lý Bãi đỗ xe Thông minh")
st.caption("Đề tài 20 (Hình thức 1 – Mức 3) | Khung giao diện khởi tạo cho TV5")

tab_gate, tab_parking, tab_stats = st.tabs([
    "1. Điều hành Làn Vào / Làn Ra",
    "2. Quản lý Bãi đỗ & Vé tháng",
    "3. Lịch sử & Thống kê",
])

with tab_gate:
    st.subheader("Điều hành Cổng Vào / Ra (Tự động & Bán tự động)")
    col_in, col_out = st.columns(2)
    with col_in:
        st.info("TODO(TV5): Khu vực Làn Vào — tải ảnh/webcam, hiển thị biển số, trạng thái Barrier.")
    with col_out:
        st.info("TODO(TV5): Khu vực Làn Ra — đối chiếu ảnh vào/ra, tính phí và xác nhận mở cổng.")

with tab_parking:
    st.subheader("Tình trạng Chỗ trống & Danh sách Vé tháng")
    st.info("TODO(TV5): Kết nối database/db.py để hiển thị chỗ trống và quản lý vé tháng.")

with tab_stats:
    st.subheader("Lịch sử Ra/Vào & Thống kê Doanh thu")
    st.info("TODO(TV5): Vẽ biểu đồ Plotly và thêm nút tải báo cáo CSV.")
