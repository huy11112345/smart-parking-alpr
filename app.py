"""TV5: Giao diện Web nội bộ quản lý bãi đỗ xe bằng Streamlit.

Tuần 1: chỉ dựng khung giao diện với dữ liệu mẫu, chưa kết nối backend.
"""

import streamlit as st
from PIL import Image, ImageDraw

st.set_page_config(
    page_title="Smart Parking ALPR — Đề tài 20",
    page_icon="🚗",
    layout="wide",
)


def sample_image(plate: str) -> Image.Image:
    """Vẽ ảnh xe mẫu kèm biển số."""
    img = Image.new("RGB", (640, 360), "#cfd8e3")
    d = ImageDraw.Draw(img)
    d.rectangle([0, 280, 640, 360], fill="#6b7280")
    d.rounded_rectangle([140, 90, 500, 290], radius=40, fill="#1f3a5f")
    d.rounded_rectangle([195, 110, 445, 180], radius=16, fill="#a9c4e2")
    for x in (170, 410):
        d.ellipse([x, 260, x + 60, 320], fill="#111827")
    d.rectangle([240, 215, 400, 260], fill="white", outline="black", width=3)
    d.text((320, 237), plate, fill="black", anchor="mm", font_size=26)
    return img


def toggle(key: str) -> None:
    st.session_state[key] = not st.session_state.get(key, False)


def gate_lane(title: str, key: str, plate: str, info: dict) -> None:
    """Một làn xe: ảnh, biển số, thông tin và trạng thái barrier."""
    with st.container(border=True):
        st.markdown(f"#### {title}")
        source = st.radio("Nguồn ảnh", ["Ảnh mẫu", "Tải ảnh", "Webcam"],
                          horizontal=True, key=f"{key}_source")
        image = sample_image(plate)
        if source == "Tải ảnh":
            image = st.file_uploader("Chọn ảnh xe", type=["jpg", "jpeg", "png"],
                                     key=f"{key}_file") or image
        elif source == "Webcam":
            image = st.camera_input("Chụp ảnh xe", key=f"{key}_cam") or image
        st.image(image, width="stretch")

        st.metric("Biển số (dữ liệu mẫu)", plate)
        for label, value in info.items():
            st.write(f"**{label}:** {value}")

        is_open = st.session_state.get(key, False)
        if is_open:
            st.success("🟢 Barrier: ĐANG MỞ")
        else:
            st.error("🔴 Barrier: ĐANG ĐÓNG")
        st.button("Đóng barrier" if is_open else "Xác nhận mở cổng",
                  key=f"{key}_btn", on_click=toggle, args=(key,),
                  width="stretch")


st.title("Hệ thống Nhận diện Biển số & Quản lý Bãi đỗ xe Thông minh")
st.caption("Đề tài 20 (Hình thức 1 – Mức 3) | Khung giao diện khởi tạo cho TV5")

tab_gate, tab_parking, tab_stats = st.tabs([
    "1. Điều hành Làn Vào / Làn Ra",
    "2. Quản lý Bãi đỗ & Vé tháng",
    "3. Lịch sử & Thống kê",
])

with tab_gate:
    st.subheader("Điều hành Cổng Vào / Ra (Tự động & Bán tự động)")
    st.radio("Chế độ vận hành", ["Tự động", "Bán tự động"], horizontal=True)
    col_in, col_out = st.columns(2)
    with col_in:
        gate_lane("Làn Vào", "gate_in", "51F-123.45",
                  {"Giờ vào": "08:15", "Loại vé": "Vé lượt"})
    with col_out:
        gate_lane("Làn Ra", "gate_out", "59A-678.90",
                  {"Giờ vào": "07:30", "Giờ ra": "10:45", "Phí gửi xe": "20.000 đ"})
        st.markdown("**Đối chiếu ảnh vào / ra**")
        a, b = st.columns(2)
        a.image(sample_image("59A-678.90"), caption="Ảnh lúc vào")
        b.image(sample_image("59A-678.90"), caption="Ảnh lúc ra")

with tab_parking:
    st.subheader("Tình trạng Chỗ trống & Danh sách Vé tháng")
    c1, c2, c3 = st.columns(3)
    c1.metric("Tổng số chỗ", 100)
    c2.metric("Đang đỗ", 63)
    c3.metric("Còn trống", 37)
    st.progress(0.63, text="Đã sử dụng 63% sức chứa")

    st.markdown("#### Danh sách vé tháng")
    keyword = st.text_input("Tìm theo biển số")
    tickets = [
        {"Biển số": "51F-123.45", "Chủ xe": "Nguyễn Văn A", "Hết hạn": "31/12/2026"},
        {"Biển số": "59A-678.90", "Chủ xe": "Trần Thị B", "Hết hạn": "15/01/2027"},
    ]
    st.dataframe([t for t in tickets if keyword.upper() in t["Biển số"]],
                 width="stretch")
    with st.expander("Đăng ký vé tháng"):
        st.text_input("Biển số xe")
        st.text_input("Tên chủ xe")
        st.date_input("Ngày hết hạn")
        if st.button("Lưu vé tháng"):
            st.info("Bản giao diện mẫu: chưa lưu dữ liệu.")

with tab_stats:
    st.subheader("Lịch sử Ra/Vào & Thống kê Doanh thu")
    m1, m2, m3 = st.columns(3)
    m1.metric("Lượt vào hôm nay", 128)
    m2.metric("Lượt ra hôm nay", 112)
    m3.metric("Doanh thu hôm nay", "1.450.000 đ")

    st.markdown("#### Doanh thu 7 ngày (nghìn đồng)")
    st.bar_chart(
        {"Ngày": ["16/12", "17/12", "18/12", "19/12", "20/12", "21/12", "22/12"],
         "Doanh thu": [1200, 1350, 1100, 1600, 1900, 1750, 1450]},
        x="Ngày", y="Doanh thu",
    )

    st.markdown("#### Lịch sử ra/vào")
    history = [
        {"Biển số": "59A-678.90", "Giờ vào": "07:30", "Giờ ra": "10:45", "Phí (đ)": 20000},
        {"Biển số": "51F-123.45", "Giờ vào": "08:15", "Giờ ra": "-", "Phí (đ)": 0},
    ]
    st.dataframe(history, width="stretch")
    csv = "\n".join([",".join(history[0])] +
                    [",".join(str(v) for v in row.values()) for row in history])
    st.download_button("Tải báo cáo CSV", csv.encode("utf-8-sig"),
                       "bao_cao_mau.csv", "text/csv")
