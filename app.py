"""TV5: Giao diện Streamlit điều hành bãi đỗ xe."""

import io
import tempfile
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import plotly.express as px
import streamlit as st
from PIL import Image

import config
from core import controller
from database import db


st.set_page_config(
    page_title="Smart Parking ALPR — Đề tài 20",
    page_icon="🚗",
    layout="wide",
)


def responsive_kwargs() -> dict[str, Any]:
    """Chọn tham số responsive theo phiên bản Streamlit."""
    try:
        parts = tuple(int(part) for part in st.__version__.split(".")[:2])
    except (AttributeError, ValueError):
        parts = (1, 36)
    return {"width": "stretch"} if parts >= (1, 50) else {"use_container_width": True}


def backend_call(function: Any, *args: Any, **kwargs: Any) -> tuple[bool, Any]:
    """Gọi backend an toàn và trả về (thành công, dữ liệu)."""
    try:
        return True, function(*args, **kwargs)
    except NotImplementedError as exc:
        st.warning(
            "Chức năng backend chưa hoàn thiện (TODO TV1-TV4). "
            f"Chi tiết: {exc}"
        )
    except FileNotFoundError as exc:
        st.error(
            "Thiếu file cần thiết. Kiểm tra models/best_plate.pt, "
            "models/yolov8n.pt hoặc file dữ liệu được backend yêu cầu. "
            f"Chi tiết: {exc}"
        )
    except (ModuleNotFoundError, ImportError) as exc:
        st.error(
            "Thiếu thư viện backend. Cài ultralytics, opencv-python và "
            "fast-plate-ocr theo requirements.txt rồi chạy lại. "
            f"Chi tiết: {exc}"
        )
    except Exception as exc:
        st.error(f"Lỗi backend: {exc}")
    return False, None


def models_ready() -> bool:
    """Kiểm tra hai trọng số bắt buộc trước khi gọi AI thật."""
    missing = [
        str(path)
        for path in (config.PLATE_MODEL_PATH, config.COCO_MODEL_PATH)
        if not path.exists()
    ]
    if missing:
        st.warning(
            "Thiếu mô hình AI. Đặt models/best_plate.pt và models/yolov8n.pt "
            "vào thư mục models/ của dự án rồi chạy lại. "
            "Thiếu: " + ", ".join(missing)
        )
        return False
    return True


def pil_to_bgr(image: Image.Image) -> np.ndarray:
    rgb = np.asarray(image.convert("RGB"), dtype=np.uint8)
    return rgb[:, :, ::-1].copy()


def uploaded_to_bgr(uploaded: Any) -> np.ndarray | None:
    """Đổi ảnh tải lên hoặc camera_input sang ndarray BGR."""
    if uploaded is None:
        return None
    try:
        raw = uploaded.getvalue() if hasattr(uploaded, "getvalue") else bytes(uploaded)
        image = Image.open(io.BytesIO(raw)).convert("RGB")
        return pil_to_bgr(image)
    except Exception as exc:
        st.error(f"Không đọc được ảnh: {exc}")
        return None


def show_image(image: Any, caption: str | None = None) -> None:
    """Hiển thị ảnh; ndarray từ controller luôn được coi là BGR."""
    if image is None:
        st.info("Không có ảnh để hiển thị.")
        return
    if isinstance(image, np.ndarray):
        st.image(image, caption=caption, channels="BGR", **responsive_kwargs())
    else:
        st.image(image, caption=caption, **responsive_kwargs())


def show_dataframe(data: Any, empty_text: str = "Không có dữ liệu.") -> None:
    if data is None or (hasattr(data, "__len__") and len(data) == 0):
        st.info(empty_text)
        return
    st.dataframe(pd.DataFrame(data), **responsive_kwargs())


def plate_of(record: Any) -> str:
    """Lấy biển số từ khóa plate_number hoặc plate."""
    if not isinstance(record, dict):
        return ""
    return str(record.get("plate_number") or record.get("plate") or "")


def session_id_of(record: Any) -> int | None:
    """Lấy mã phiên từ khóa session_id hoặc id."""
    if not isinstance(record, dict):
        return None
    value = record.get("session_id")
    if value is None:
        value = record.get("id")
    try:
        return int(value) if value is not None else None
    except (TypeError, ValueError):
        return None


def ticket_id_of(record: Any) -> int | None:
    """Lấy mã vé từ khóa ticket_id hoặc id."""
    if not isinstance(record, dict):
        return None
    value = record.get("ticket_id")
    if value is None:
        value = record.get("id")
    try:
        return int(value) if value is not None else None
    except (TypeError, ValueError):
        return None


def vehicle_type_value(value: Any) -> str:
    return value if value in config.VALID_VEHICLE_TYPES else "unknown"


def candidate_label(candidate: dict[str, Any]) -> str:
    session_id = session_id_of(candidate)
    plate = plate_of(candidate)
    return f"{plate or 'Chưa có biển'} — phiên {session_id if session_id is not None else 'không có mã'}"


def render_barrier(key: str, plate: str) -> None:
    """Hiển thị trạng thái barrier và nút mô phỏng đóng."""
    if st.session_state.get(f"{key}_barrier_open", False):
        st.success("Barrier: ĐANG MỞ")
        if st.button("Đóng barrier (mô phỏng)", key=f"{key}_close"):
            ok, _ = backend_call(
                db.write_log,
                "BARRIER_CLOSE",
                "Mô phỏng đóng barrier",
                plate=plate,
                user="staff",
            )
            if ok:
                st.session_state[f"{key}_barrier_open"] = False
                st.success("Đã đóng barrier và ghi nhật ký.")
                st.rerun()
    else:
        st.error("Barrier: ĐANG ĐÓNG")


def show_manual_entry_form(key: str, result: dict[str, Any], image_bgr: np.ndarray | None) -> None:
    """Form xác nhận thủ công cho Làn Vào."""
    if st.session_state.get(f"{key}_manual_success", False):
        st.success("Đã xác nhận mở cổng ở chế độ bán tự động.")
        return

    with st.form(f"{key}_manual_entry_form"):
        plate = st.text_input("Biển số", value=result.get("plate_number", ""))
        vehicle_type = st.selectbox(
            "Loại xe",
            list(config.VALID_VEHICLE_TYPES),
            index=list(config.VALID_VEHICLE_TYPES).index(
                vehicle_type_value(result.get("vehicle_type"))
            ),
        )
        note = st.text_area("Ghi chú", value="")
        submitted = st.form_submit_button("Xác nhận mở cổng")

    if submitted:
        if not plate.strip():
            st.warning("Vui lòng nhập biển số.")
        elif image_bgr is None:
            st.warning("Không có ảnh để xác nhận.")
        else:
            with st.spinner("Đang xác nhận thủ công..."):
                ok, response = backend_call(
                    controller.confirm_manual_entry,
                    plate.strip(),
                    vehicle_type,
                    image_bgr,
                    note,
                )
            if ok:
                st.session_state[f"{key}_manual_success"] = True
                st.session_state[f"{key}_barrier_open"] = True
                st.session_state[f"{key}_manual_plate"] = plate.strip()
                st.rerun()


def show_manual_exit_form(
    key: str,
    result: dict[str, Any],
    image_bgr: np.ndarray | None,
) -> None:
    """Form xác nhận thủ công cho Làn Ra."""
    if st.session_state.get(f"{key}_manual_success", False):
        st.success("Đã xác nhận mở cổng ở chế độ bán tự động.")
        return

    candidates = result.get("candidates") or []
    st.markdown("**Ứng viên gần đúng**")
    show_dataframe(candidates, "Không có ứng viên gần đúng.")
    if candidates:
        candidate_options = list(enumerate(candidates))
        candidate_choice = st.selectbox(
            "Chọn ứng viên",
            candidate_options,
            format_func=lambda item: candidate_label(item[1]),
            key=f"{key}_candidate_choice",
        )
        selected_record = candidate_choice[1]
    else:
        selected_record = None

    matched_session = result.get("matched_session")
    with st.expander("Phiên khớp"):
        if matched_session:
            st.json(matched_session)
        else:
            st.info("Không có phiên khớp.")
    st.write(f"Khớp chính xác: {'Có' if result.get('exact_match') else 'Không'}")

    if not candidates:
        ok, active_sessions = backend_call(db.list_active_sessions, "")
        active_sessions = active_sessions if ok and isinstance(active_sessions, list) else []
        st.markdown("**Phiên đang gửi**")
        show_dataframe(active_sessions, "Không có phiên đang gửi.")
        if active_sessions:
            active_options = list(enumerate(active_sessions))
            active_choice = st.selectbox(
                "Chọn phiên đang gửi",
                active_options,
                format_func=lambda item: candidate_label(item[1]),
                key=f"{key}_active_choice",
            )
            selected_record = active_choice[1]

    selected_id = session_id_of(selected_record)
    selected_plate = plate_of(selected_record)
    if selected_record is not None and selected_id is None:
        st.warning("Ứng viên này không có mã phiên; vui lòng nhập mã phiên thủ công.")

    suffix = str(selected_id) if selected_id is not None else "manual"
    with st.form(f"{key}_manual_exit_form"):
        final_plate = st.text_input(
            "Biển số",
            value=selected_plate or result.get("plate_number", ""),
            key=f"{key}_manual_plate_{suffix}",
        )
        session_id = st.number_input(
            "Mã phiên",
            min_value=0,
            step=1,
            value=selected_id or 0,
            key=f"{key}_manual_session_{suffix}",
        )
        note = st.text_area("Ghi chú", value="", key=f"{key}_manual_note")
        submitted = st.form_submit_button("Xác nhận mở cổng")

    if submitted:
        if not final_plate.strip():
            st.warning("Vui lòng nhập biển số.")
        elif int(session_id) <= 0:
            st.warning("Vui lòng chọn hoặc nhập mã phiên hợp lệ.")
        elif image_bgr is None:
            st.warning("Không có ảnh để xác nhận.")
        else:
            with st.spinner("Đang xác nhận thủ công..."):
                ok, _ = backend_call(
                    controller.confirm_manual_exit,
                    int(session_id),
                    final_plate.strip(),
                    image_bgr,
                    note,
                )
            if ok:
                st.session_state[f"{key}_manual_success"] = True
                st.session_state[f"{key}_barrier_open"] = True
                st.session_state[f"{key}_manual_plate"] = final_plate.strip()
                st.rerun()


def render_gate_result(
    key: str,
    lane: str,
    result: dict[str, Any],
    image_bgr: np.ndarray | None,
    is_video: bool,
) -> None:
    """Hiển thị kết quả điều hành và nhánh bán tự động."""
    decision = result.get("decision", "")
    st.markdown("**Kết quả nhận diện**")
    st.metric("Biển số", result.get("plate_number") or "Chưa đọc")
    st.write(result.get("reason", ""))

    annotated = result.get("annotated_image")
    plate_crop = result.get("plate_crop")
    if annotated is None and is_video:
        st.warning("Không chọn được khung hình phù hợp từ video")
    else:
        show_image(annotated, "Ảnh gắn khung")
    if plate_crop is None and decision == "MANUAL_CONFIRM":
        st.warning("Không có ảnh cắt biển số; cần xác nhận tay.")
    show_image(plate_crop, "Ảnh cắt biển số")

    if lane == "OUT":
        left, right = st.columns(2)
        with left:
            show_image(result.get("entry_image_path"), "Ảnh lúc vào")
        with right:
            show_image(annotated, "Ảnh lúc ra")
        st.metric("Thời gian gửi (phút)", result.get("duration_minutes", 0))
        st.metric("Phí", f"{result.get('fee', 0):,.0f} đ")
        monthly_status = result.get("monthly_status")
        if monthly_status is None:
            monthly_status = "Có vé tháng" if result.get("is_monthly") else "Vé lượt"
        st.write(f"Trạng thái vé: {monthly_status}")

    if decision == "AUTO_OPEN":
        st.session_state[f"{key}_barrier_open"] = True
        st.success("Tự động mở cổng.")
    elif decision == "DENY":
        st.session_state[f"{key}_barrier_open"] = False
        st.error("Yêu cầu bị từ chối.")
    elif decision == "MANUAL_CONFIRM":
        st.session_state[f"{key}_barrier_open"] = False
        if lane == "IN":
            show_manual_entry_form(key, result, image_bgr)
        else:
            show_manual_exit_form(key, result, image_bgr)

    render_barrier(key, result.get("plate_number", ""))


def gate_lane(title: str, key: str, lane: str) -> None:
    """Một làn xe với 4 nguồn dữ liệu."""
    with st.container(border=True):
        st.markdown(f"#### {title}")
        source = st.radio(
            "Nguồn dữ liệu",
            ["Tải ảnh", "Video", "Webcam"],
            horizontal=True,
            key=f"{key}_source",
        )
        image_bgr: np.ndarray | None = None
        video_file = None

        if source == "Tải ảnh":
            uploaded = st.file_uploader(
                "Chọn ảnh xe",
                type=["jpg", "jpeg", "png"],
                key=f"{key}_file",
            )
            image_bgr = uploaded_to_bgr(uploaded)
            show_image(image_bgr)
        elif source == "Video":
            video_file = st.file_uploader(
                "Chọn video",
                type=["mp4", "avi", "mov"],
                key=f"{key}_video",
            )
            if video_file is None:
                st.info("Hãy chọn một file video.")
        else:
            camera = st.camera_input("Chụp ảnh xe", key=f"{key}_camera")
            image_bgr = uploaded_to_bgr(camera)
            show_image(image_bgr)

        if st.button("Nhận diện", key=f"{key}_recognize"):
            if source == "Video":
                if video_file is None:
                    st.warning("Vui lòng chọn video.")
                elif not models_ready():
                    pass
                else:
                    temp_path: Path | None = None
                    ok = False
                    result = None
                    try:
                        suffix = Path(video_file.name).suffix or ".mp4"
                        with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
                            tmp.write(video_file.getvalue())
                            temp_path = Path(tmp.name)
                        with st.spinner("Đang xử lý video..."):
                            ok, result = backend_call(
                                controller.process_video,
                                str(temp_path),
                                lane=lane,
                                auto_threshold=config.AUTO_THRESHOLD,
                            )
                    except Exception as exc:
                        st.error(f"Không xử lý được video: {exc}")
                    finally:
                        if temp_path is not None and temp_path.exists():
                            try:
                                temp_path.unlink()
                            except OSError as exc:
                                st.warning(f"Không xóa được file tạm: {exc}")
                    if ok and isinstance(result, dict):
                        image_bgr = result.get("annotated_image")
                        st.session_state[f"{key}_result"] = result
                        st.session_state[f"{key}_image"] = image_bgr
                        st.session_state[f"{key}_is_video"] = True
            elif image_bgr is None:
                st.warning("Vui lòng chọn hoặc chụp ảnh.")
            else:
                function = controller.process_entry if lane == "IN" else controller.process_exit
                if not models_ready():
                    ok, result = False, None
                else:
                    with st.spinner("Đang nhận diện bằng AI..."):
                        ok, result = backend_call(
                            function,
                            image_bgr,
                            auto_threshold=config.AUTO_THRESHOLD,
                        )
                if ok:
                    st.session_state[f"{key}_result"] = result
                    st.session_state[f"{key}_image"] = image_bgr
                    st.session_state[f"{key}_is_video"] = False

        result = st.session_state.get(f"{key}_result")
        if isinstance(result, dict):
            render_gate_result(
                key,
                lane,
                result,
                st.session_state.get(f"{key}_image"),
                bool(st.session_state.get(f"{key}_is_video", False)),
            )


def parking_tab() -> None:
    st.subheader("Tình trạng Chỗ trống & Danh sách Vé tháng")

    capacity_columns = st.columns(2)
    for column, vehicle_type in zip(capacity_columns, ("car", "motorbike")):
        with column:
            ok, capacity = backend_call(db.check_capacity, vehicle_type)
            if ok:
                available = int(capacity.get("available", False))
                used = int(capacity.get("used", 0))
                max_cap = int(capacity.get("max_cap", 0))
                st.metric(
                    "Xe máy" if vehicle_type == "motorbike" else "Ô tô",
                    f"{max_cap - used} chỗ trống",
                )
                ratio = min(max(used / max_cap, 0.0), 1.0) if max_cap else 0.0
                st.progress(ratio, text=f"Đã dùng {used}/{max_cap}")

    st.markdown("#### Xe đang gửi")
    keyword = st.text_input("Tìm theo biển số", key="active_keyword")
    ok, active_sessions = backend_call(db.list_active_sessions, keyword)
    show_dataframe(active_sessions if ok else [], "Không có xe đang gửi.")

    st.markdown("#### Vé tháng")
    active_only = st.checkbox("Chỉ hiện vé còn hạn", value=False)
    ok, monthly_tickets = backend_call(db.list_monthly_tickets, active_only=active_only)
    monthly_tickets = monthly_tickets if ok and isinstance(monthly_tickets, list) else []
    show_dataframe(monthly_tickets, "Không có vé tháng.")

    with st.expander("Thêm vé tháng"):
        with st.form("add_ticket_form"):
            plate = st.text_input("Biển số")
            vehicle_type = st.selectbox("Loại xe", list(config.VALID_VEHICLE_TYPES))
            owner = st.text_input("Chủ xe")
            start_date = st.date_input("Ngày bắt đầu", value=date.today())
            end_date = st.date_input("Ngày kết thúc", value=date.today() + timedelta(days=30))
            submitted = st.form_submit_button("Lưu vé tháng")
        if submitted:
            if not plate.strip():
                st.warning("Vui lòng nhập biển số.")
            elif end_date < start_date:
                st.warning("Ngày kết thúc phải sau ngày bắt đầu.")
            else:
                ok, _ = backend_call(
                    db.add_monthly_ticket,
                    plate.strip(),
                    vehicle_type,
                    owner.strip(),
                    start_date.isoformat(),
                    end_date.isoformat(),
                )
                if ok:
                    st.success("Đã thêm vé tháng.")
                    st.rerun()

    with st.expander("Sửa vé tháng"):
        with st.form("update_ticket_form"):
            ticket_id = st.number_input("Mã vé", min_value=1, step=1)
            plate = st.text_input("Biển số mới")
            vehicle_type = st.selectbox(
                "Loại xe mới",
                list(config.VALID_VEHICLE_TYPES),
                key="update_vehicle",
            )
            owner = st.text_input("Chủ xe mới")
            start_date = st.date_input("Ngày bắt đầu mới", value=date.today())
            end_date = st.date_input("Ngày kết thúc mới", value=date.today() + timedelta(days=30))
            submitted = st.form_submit_button("Cập nhật vé")
        if submitted:
            if not plate.strip():
                st.warning("Vui lòng nhập biển số.")
            elif end_date < start_date:
                st.warning("Ngày kết thúc phải sau ngày bắt đầu.")
            else:
                ok, _ = backend_call(
                    db.update_monthly_ticket,
                    int(ticket_id),
                    plate=plate.strip(),
                    vehicle_type=vehicle_type,
                    owner=owner.strip(),
                    start_date=start_date.isoformat(),
                    end_date=end_date.isoformat(),
                )
                if ok:
                    st.success("Đã cập nhật vé tháng.")
                    st.rerun()

    with st.expander("Gia hạn vé tháng"):
        with st.form("renew_ticket_form"):
            ticket_id = st.number_input("Mã vé cần gia hạn", min_value=1, step=1)
            months = st.number_input("Số tháng gia hạn", min_value=1, step=1)
            submitted = st.form_submit_button("Gia hạn")
        if submitted:
            ok, _ = backend_call(db.renew_monthly_ticket, int(ticket_id), int(months))
            if ok:
                st.success("Đã gia hạn vé tháng.")
                st.rerun()

    with st.expander("Xóa vé tháng"):
        with st.form("delete_ticket_form"):
            ticket_id = st.number_input("Mã vé cần xóa", min_value=1, step=1)
            confirmed = st.checkbox("Xác nhận xóa vé")
            submitted = st.form_submit_button("Xóa vé")
        if submitted:
            if not confirmed:
                st.warning("Vui lòng tick xác nhận trước khi xóa.")
            else:
                ok, _ = backend_call(db.delete_monthly_ticket, int(ticket_id))
                if ok:
                    st.success("Đã xóa vé tháng.")
                    st.rerun()


def build_history_charts(history: list[dict[str, Any]]) -> None:
    """Tổng hợp lưu lượng và doanh thu theo ngày và loại xe."""
    frame = pd.DataFrame(history)
    if frame.empty or "entry_time" not in frame.columns:
        st.info("Chưa có dữ liệu đủ để vẽ biểu đồ.")
        return

    frame["date"] = pd.to_datetime(frame["entry_time"], errors="coerce").dt.date
    if "vehicle_type" not in frame.columns:
        frame["vehicle_type"] = "unknown"
    else:
        frame["vehicle_type"] = frame["vehicle_type"].fillna("unknown")
    frame["fee"] = pd.to_numeric(frame.get("fee", 0), errors="coerce").fillna(0)
    frame = frame.dropna(subset=["date"])
    if frame.empty:
        st.info("Chưa có dữ liệu ngày hợp lệ để vẽ biểu đồ.")
        return

    flow = frame.groupby(["date", "vehicle_type"]).size().reset_index(name="lượt")
    revenue = frame.groupby(["date", "vehicle_type"])["fee"].sum().reset_index()
    flow_chart = px.bar(
        flow,
        x="date",
        y="lượt",
        color="vehicle_type",
        barmode="group",
        title="Lưu lượng theo ngày và loại xe",
    )
    revenue_chart = px.bar(
        revenue,
        x="date",
        y="fee",
        color="vehicle_type",
        barmode="group",
        title="Doanh thu theo ngày và loại xe",
    )
    st.plotly_chart(flow_chart, **responsive_kwargs())
    st.plotly_chart(revenue_chart, **responsive_kwargs())


def stats_tab() -> None:
    st.subheader("Lịch sử Ra/Vào & Thống kê Doanh thu")

    with st.container(border=True):
        plate = st.text_input("Biển số", key="history_plate")
        date_range = st.date_input(
            "Khoảng ngày",
            value=(date.today() - timedelta(days=7), date.today()),
            key="history_dates",
        )
        if isinstance(date_range, (tuple, list)) and len(date_range) == 2:
            date_from = date_range[0].isoformat()
            date_to = date_range[1].isoformat()
        else:
            date_from = date_to = None
        mode_options = ["Tất cả", "AUTO_OPEN", "MANUAL_CONFIRM", "DENY"]
        mode_label = st.selectbox("Chế độ", mode_options)
        mode = None if mode_label == "Tất cả" else mode_label
        vehicle_type_label = st.selectbox(
            "Loại xe",
            ["Tất cả", *config.VALID_VEHICLE_TYPES],
        )

    ok, history = backend_call(
        db.query_history,
        plate=plate.strip() or None,
        date_from=date_from,
        date_to=date_to,
        mode=mode,
    )
    history = history if ok and isinstance(history, list) else []
    if vehicle_type_label != "Tất cả":
        history = [
            row
            for row in history
            if isinstance(row, dict) and row.get("vehicle_type") == vehicle_type_label
        ]

    ok, stats = backend_call(db.get_dashboard_stats)
    if ok and isinstance(stats, dict):
        columns = st.columns(4)
        columns[0].metric("Xe ô tô đang gửi", stats.get("active_cars", 0))
        columns[1].metric("Xe máy đang gửi", stats.get("active_motorbikes", 0))
        columns[2].metric("Doanh thu hôm nay", f"{stats.get('today_revenue', 0):,.0f} đ")
        columns[3].metric("Tỷ lệ tự động", f"{stats.get('auto_rate', 0.0):.1%}")

    st.markdown("#### Biểu đồ")
    build_history_charts(history)

    st.markdown("#### Lịch sử")
    show_dataframe(history, "Không có lịch sử phù hợp.")

    st.markdown("#### Nhật ký hệ thống")
    ok, logs = backend_call(db.get_logs, limit=200)
    show_dataframe(logs if ok else [], "Không có nhật ký.")

    ok, csv_data = backend_call(db.export_history_csv, date_from, date_to)
    if ok:
        st.download_button(
            "Tải lịch sử CSV",
            data=csv_data,
            file_name="lich_su_bai_do.csv",
            mime="text/csv",
        )


st.title("Hệ thống Nhận diện Biển số & Quản lý Bãi đỗ xe Thông minh")
st.caption("Đề tài 20 (Hình thức 1 – Mức 3) | Giao diện vận hành TV5")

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
        gate_lane("Làn Vào", "gate_in", "IN")
    with col_out:
        gate_lane("Làn Ra", "gate_out", "OUT")

with tab_parking:
    parking_tab()

with tab_stats:
    stats_tab()
