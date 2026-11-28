from __future__ import annotations

import csv
import json
import os
from pathlib import Path
from zipfile import ZipFile

import matplotlib.pyplot as plt
from docx import Document
from docx.enum.section import WD_ORIENT
from docx.enum.style import WD_STYLE_TYPE
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Inches, Pt, RGBColor


PROJECT = Path(__file__).resolve().parents[1]
DOCS = PROJECT / "docs"
ASSETS = DOCS / "_generated_assets"
OUTPUT = DOCS / "TAI_LIEU_KY_THUAT_YOLO_MAPILLARY_BIEN_SO.docx"
DATASET = Path(
    os.environ.get(
        "VMS_DOC_DATASET",
        PROJECT / "data" / "datasets" / "mapillary_yolo_human_vehicles_yolo_v2",
    )
)
TRAIN_RUN = Path(
    os.environ.get(
        "VMS_DOC_TRAIN_RUN",
        PROJECT / "runs" / "train" / "yolo26l_mapillary6_v2_1280p_stage2",
    )
)

NAVY = "17365D"
BLUE = "2F75B5"
LIGHT_BLUE = "D9EAF7"
LIGHT_GRAY = "F2F2F2"
MID_GRAY = "D9E1F2"
GREEN = "E2F0D9"
AMBER = "FFF2CC"
RED = "FCE4D6"
WHITE = "FFFFFF"


def set_cell_shading(cell, fill: str) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    shd = tc_pr.find(qn("w:shd"))
    if shd is None:
        shd = OxmlElement("w:shd")
        tc_pr.append(shd)
    shd.set(qn("w:fill"), fill)


def set_cell_margins(cell, top=90, start=100, bottom=90, end=100) -> None:
    tc = cell._tc
    tc_pr = tc.get_or_add_tcPr()
    tc_mar = tc_pr.first_child_found_in("w:tcMar")
    if tc_mar is None:
        tc_mar = OxmlElement("w:tcMar")
        tc_pr.append(tc_mar)
    for margin, value in (("top", top), ("start", start), ("bottom", bottom), ("end", end)):
        node = tc_mar.find(qn(f"w:{margin}"))
        if node is None:
            node = OxmlElement(f"w:{margin}")
            tc_mar.append(node)
        node.set(qn("w:w"), str(value))
        node.set(qn("w:type"), "dxa")


def set_repeat_table_header(row) -> None:
    tr_pr = row._tr.get_or_add_trPr()
    tbl_header = OxmlElement("w:tblHeader")
    tbl_header.set(qn("w:val"), "true")
    tr_pr.append(tbl_header)


def set_keep_with_next(paragraph, value=True) -> None:
    paragraph.paragraph_format.keep_with_next = value


def add_field(paragraph, instruction: str, placeholder: str = "Cập nhật trường trong Microsoft Word (Ctrl+A, F9)") -> None:
    run = paragraph.add_run()
    fld_char = OxmlElement("w:fldChar")
    fld_char.set(qn("w:fldCharType"), "begin")
    instr_text = OxmlElement("w:instrText")
    instr_text.set(qn("xml:space"), "preserve")
    instr_text.text = instruction
    separate = OxmlElement("w:fldChar")
    separate.set(qn("w:fldCharType"), "separate")
    text = OxmlElement("w:t")
    text.text = placeholder
    end = OxmlElement("w:fldChar")
    end.set(qn("w:fldCharType"), "end")
    run._r.extend([fld_char, instr_text, separate, text, end])


def add_page_number(paragraph) -> None:
    paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
    paragraph.add_run("Trang ")
    add_field(paragraph, "PAGE", "1")
    paragraph.add_run(" / ")
    add_field(paragraph, "NUMPAGES", "1")


def configure_styles(doc: Document) -> None:
    styles = doc.styles
    normal = styles["Normal"]
    normal.font.name = "Aptos"
    normal._element.rPr.rFonts.set(qn("w:eastAsia"), "Aptos")
    normal.font.size = Pt(10.5)
    normal.paragraph_format.space_after = Pt(5)
    normal.paragraph_format.line_spacing = 1.12

    for name, size, color in (
        ("Title", 28, NAVY),
        ("Subtitle", 14, BLUE),
        ("Heading 1", 17, NAVY),
        ("Heading 2", 13, BLUE),
        ("Heading 3", 11, NAVY),
    ):
        style = styles[name]
        style.font.name = "Aptos Display"
        style._element.rPr.rFonts.set(qn("w:eastAsia"), "Aptos Display")
        style.font.size = Pt(size)
        style.font.color.rgb = RGBColor.from_string(color)
        style.font.bold = name != "Subtitle"
        style.paragraph_format.keep_with_next = True
        style.paragraph_format.space_before = Pt(10 if name != "Title" else 0)
        style.paragraph_format.space_after = Pt(5)

    if "Code Block" not in styles:
        style = styles.add_style("Code Block", WD_STYLE_TYPE.PARAGRAPH)
    else:
        style = styles["Code Block"]
    style.font.name = "Cascadia Mono"
    style._element.rPr.rFonts.set(qn("w:eastAsia"), "Cascadia Mono")
    style.font.size = Pt(8.2)
    style.paragraph_format.left_indent = Cm(0.3)
    style.paragraph_format.right_indent = Cm(0.2)
    style.paragraph_format.space_before = Pt(3)
    style.paragraph_format.space_after = Pt(6)

    if "Caption Custom" not in styles:
        cap = styles.add_style("Caption Custom", WD_STYLE_TYPE.PARAGRAPH)
    else:
        cap = styles["Caption Custom"]
    cap.font.name = "Aptos"
    cap.font.size = Pt(9)
    cap.font.italic = True
    cap.font.color.rgb = RGBColor(89, 89, 89)
    cap.paragraph_format.space_after = Pt(8)


def configure_page(doc: Document) -> None:
    section = doc.sections[0]
    section.top_margin = Cm(1.8)
    section.bottom_margin = Cm(1.6)
    section.left_margin = Cm(2.2)
    section.right_margin = Cm(1.8)
    section.header_distance = Cm(0.7)
    section.footer_distance = Cm(0.7)
    header = section.header.paragraphs[0]
    header.text = "PROJECT YOLO DETECTOR PLATE  |  TÀI LIỆU KỸ THUẬT"
    header.style = doc.styles["Caption Custom"]
    header.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    add_page_number(section.footer.paragraphs[0])


def add_heading(doc: Document, text: str, level: int = 1):
    return doc.add_heading(text, level=level)


def add_para(doc: Document, text: str = "", *, bold_prefix: str | None = None, style=None):
    p = doc.add_paragraph(style=style)
    if bold_prefix and text.startswith(bold_prefix):
        p.add_run(bold_prefix).bold = True
        p.add_run(text[len(bold_prefix):])
    else:
        p.add_run(text)
    return p


def add_bullets(doc: Document, items: list[str], level: int = 0) -> None:
    for item in items:
        p = doc.add_paragraph(style="List Bullet" if level == 0 else "List Bullet 2")
        p.add_run(item)


def add_numbered(doc: Document, items: list[str]) -> None:
    for item in items:
        p = doc.add_paragraph(style="List Number")
        p.add_run(item)


def add_code(doc: Document, code: str) -> None:
    p = doc.add_paragraph(style="Code Block")
    p.paragraph_format.keep_together = True
    p.add_run(code.strip("\n"))
    p_pr = p._p.get_or_add_pPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:fill"), "F7F7F7")
    p_pr.append(shd)
    borders = OxmlElement("w:pBdr")
    left = OxmlElement("w:left")
    left.set(qn("w:val"), "single")
    left.set(qn("w:sz"), "12")
    left.set(qn("w:space"), "6")
    left.set(qn("w:color"), BLUE)
    borders.append(left)
    p_pr.append(borders)


def add_note(doc: Document, title: str, text: str, color: str = AMBER) -> None:
    table = doc.add_table(rows=1, cols=1)
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    cell = table.cell(0, 0)
    set_cell_shading(cell, color)
    set_cell_margins(cell, 120, 140, 120, 140)
    p = cell.paragraphs[0]
    p.add_run(title + ": ").bold = True
    p.add_run(text)
    doc.add_paragraph().paragraph_format.space_after = Pt(0)


def add_table(doc: Document, headers: list[str], rows: list[list[object]], widths=None):
    table = doc.add_table(rows=1, cols=len(headers))
    table.style = "Table Grid"
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.autofit = True
    hdr = table.rows[0]
    set_repeat_table_header(hdr)
    for i, value in enumerate(headers):
        cell = hdr.cells[i]
        set_cell_shading(cell, NAVY)
        cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
        run = cell.paragraphs[0].add_run(str(value))
        run.bold = True
        run.font.color.rgb = RGBColor(255, 255, 255)
        if widths:
            cell.width = Cm(widths[i])
    for row_i, values in enumerate(rows):
        cells = table.add_row().cells
        for i, value in enumerate(values):
            cells[i].text = str(value)
            cells[i].vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
            set_cell_margins(cells[i])
            if row_i % 2:
                set_cell_shading(cells[i], "F8FAFC")
            for p in cells[i].paragraphs:
                p.paragraph_format.space_after = Pt(1)
                p.paragraph_format.space_before = Pt(1)
                for run in p.runs:
                    run.font.size = Pt(8.8)
    return table


def add_caption(doc: Document, text: str) -> None:
    p = doc.add_paragraph(text, style="Caption Custom")
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER


def create_charts() -> tuple[Path, Path]:
    ASSETS.mkdir(parents=True, exist_ok=True)
    class_chart = ASSETS / "class_distribution.png"
    result_chart = ASSETS / "stage2_metrics.png"
    manifest_path = DATASET / "conversion_manifest.json"
    results_path = TRAIN_RUN / "results.csv"
    if not manifest_path.is_file() or not results_path.is_file():
        if class_chart.is_file() and result_chart.is_file():
            return class_chart, result_chart
        missing = [
            str(path)
            for path in (manifest_path, results_path)
            if not path.is_file()
        ]
        raise FileNotFoundError(
            "Missing chart source(s) and no generated fallback is available: "
            + ", ".join(missing)
        )
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    counts = manifest["class_box_counts"]
    fig, ax = plt.subplots(figsize=(9.5, 4.2))
    names = list(counts)
    values = [counts[n] for n in names]
    bars = ax.bar(names, values, color=["#5B9BD5", "#70AD47", "#ED7D31", "#4472C4", "#FFC000", "#A5A5A5"])
    ax.set_title("Phân bố bbox — Mapillary YOLO v2/no-group")
    ax.set_ylabel("Số bounding box")
    ax.grid(axis="y", alpha=.2)
    ax.tick_params(axis="x", rotation=20)
    for bar, value in zip(bars, values):
        ax.text(bar.get_x() + bar.get_width()/2, value, f"{value:,}", ha="center", va="bottom", fontsize=8)
    fig.tight_layout()
    fig.savefig(class_chart, dpi=180, bbox_inches="tight")
    plt.close(fig)

    with results_path.open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    epochs = [int(row["epoch"].strip()) for row in rows]
    def vals(name: str):
        key = next(k for k in rows[0] if k.strip() == name)
        return [float(row[key]) for row in rows]
    fig, ax = plt.subplots(figsize=(9.5, 4.2))
    ax.plot(epochs, vals("metrics/mAP50(B)"), label="mAP@0.50", linewidth=2)
    ax.plot(epochs, vals("metrics/mAP50-95(B)"), label="mAP@0.50:0.95", linewidth=2)
    ax.plot(epochs, vals("metrics/precision(B)"), label="Precision", alpha=.8)
    ax.plot(epochs, vals("metrics/recall(B)"), label="Recall", alpha=.8)
    ax.axvline(16, color="#C00000", linestyle="--", linewidth=1, label="best.pt (epoch 16)")
    ax.set_title("Metric validation — production stage2")
    ax.set_xlabel("Epoch")
    ax.set_ylim(0, 1)
    ax.grid(alpha=.2)
    ax.legend(ncol=3, fontsize=8)
    fig.tight_layout()
    fig.savefig(result_chart, dpi=180, bbox_inches="tight")
    plt.close(fig)
    return class_chart, result_chart


def build_document() -> None:
    class_chart, result_chart = create_charts()
    doc = Document()
    configure_styles(doc)
    configure_page(doc)
    doc.core_properties.title = "Tài liệu kỹ thuật YOLO Mapillary và nhận diện biển số"
    doc.core_properties.subject = "Chuẩn bị dữ liệu, train model và inference"
    doc.core_properties.author = "Nhóm phát triển Project YOLO Detector Plate"
    doc.core_properties.keywords = "YOLO26, Mapillary Vistas, BoT-SORT, license plate, TensorRT"

    # Cover
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_before = Pt(80)
    run = p.add_run("TÀI LIỆU KỸ THUẬT")
    run.bold = True
    run.font.size = Pt(18)
    run.font.color.rgb = RGBColor.from_string(BLUE)
    p = doc.add_paragraph(style="Title")
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.add_run("HỆ THỐNG YOLO MAPILLARY\nVÀ NHẬN DIỆN BIỂN SỐ")
    p = doc.add_paragraph(style="Subtitle")
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.add_run("Từ dữ liệu polygon → YOLO detection → huấn luyện → inference ảnh/video/API")
    bar = doc.add_table(rows=1, cols=1)
    bar.cell(0, 0).height = Cm(0.25)
    set_cell_shading(bar.cell(0, 0), BLUE)
    doc.add_paragraph()
    meta = add_table(doc, ["Thuộc tính", "Giá trị"], [
        ["Phạm vi", "Chuỗi xử lý dữ liệu, huấn luyện và suy luận của hệ thống nhận diện biển số"],
        ["Phiên bản tài liệu", "1.0"],
        ["Ngày lập", "04/09/2026"],
        ["Môi trường đã kiểm tra", "Windows; Python 3.11.9; Ultralytics 8.4.117; RTX 3060 Ti 8 GB"],
        ["Đối tượng sử dụng", "Kỹ sư dữ liệu, ML engineer, backend/AI integration, vận hành"],
    ], widths=[4, 12])
    doc.add_paragraph()
    p = doc.add_paragraph("Trạng thái: AS-BUILT / tài liệu hóa theo mã nguồn và artifact hiện có")
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.runs[0].italic = True
    doc.add_page_break()

    add_heading(doc, "Kiểm soát tài liệu", 1)
    add_table(doc, ["Phiên bản", "Ngày", "Nội dung", "Nguồn xác minh"], [[
        "1.0", "04/09/2026", "Bản đầu: dữ liệu, train, inference, API, TensorRT và vận hành",
        "Logic triển khai, manifest dataset, tham số/kết quả train và metadata checkpoint"
    ]])
    add_heading(doc, "Mục lục", 1)
    p = doc.add_paragraph()
    add_field(p, 'TOC \\o "1-3" \\h \\z \\u')
    add_note(doc, "Cách cập nhật mục lục", "Mở file bằng Microsoft Word, nhấn Ctrl+A rồi F9; chọn cập nhật toàn bộ bảng.", LIGHT_BLUE)
    doc.add_page_break()

    add_heading(doc, "1. Mục tiêu, phạm vi và kết luận chính", 1)
    add_para(doc, "Tài liệu mô tả toàn bộ chuỗi kỹ thuật đang tồn tại trên máy: chuyển Mapillary Vistas v2.0 từ polygon sang YOLO sáu lớp; huấn luyện object detector YOLO26l; tích hợp object/plate/character detector; tracking, tổng hợp OCR theo thời gian; chạy offline, worker/API và TensorRT.")
    add_heading(doc, "1.1 Kết luận as-built", 2)
    add_bullets(doc, [
        "Dataset production sau bước chuyển đổi no-group có 18.000 ảnh train, 2.000 ảnh val, 5.000 ảnh test và 242.066 bbox train+val.",
        "Checkpoint object production trùng SHA-256 với checkpoint tốt nhất của giai đoạn train thứ hai; best epoch 16, mAP50=0,54410 và mAP50-95=0,35595.",
        "Inference production là chuỗi ba detector: object YOLO → BoT-SORT/GMC/ReID → plate YOLO trên crop xe → character YOLO trên crop biển → kiểm tra cú pháp và consensus toàn video.",
        "Object model có sáu lớp nhưng pipeline inference chỉ đưa car, motorcycle, bus, truck qua tracking/đọc biển; person và bicycle hiện bị lọc khỏi output nghiệp vụ.",
        "Bản GPU giữ model trong VRAM, prefetch 8 frame, microbatch 4 frame, crop batch 8, FP16; có cơ chế giảm batch khi CUDA OOM.",
    ])
    add_note(doc, "Sai lệch cần biết", "Mapping no-group thực tế KHÔNG chứa human--person--person-group, dù mô tả cũ từng nói gộp năm nhãn human kể cả person-group. Tài liệu này lấy hành vi xử lý thực tế làm chuẩn.", RED)

    add_heading(doc, "1.2 Ngoài phạm vi", 2)
    add_bullets(doc, [
        "Không tái huấn luyện model trong quá trình lập tài liệu.",
        "Không đánh giá lại trên test chính thức Mapillary vì split testing không có ground truth công khai.",
        "Không công bố credential nội bộ. Mã nguồn API hiện có credential hard-code; tài liệu chỉ dùng placeholder và đưa khuyến nghị khắc phục.",
    ])

    add_heading(doc, "2. Kiến trúc tổng thể", 1)
    add_table(doc, ["Giai đoạn", "Input", "Xử lý chính", "Output"], [
        ["1. Convert", "Mapillary JPG + polygon JSON", "Lọc 9 source label; polygon envelope; chuẩn hóa xywh", "Dataset YOLO 6 lớp + manifest"],
        ["2. Train", "data.yaml + yolo26l.pt", "Transfer learning, 1280 px, AMP, batch 2", "best.pt / last.pt + metric"],
        ["3. Object", "Ảnh hoặc frame video", "YOLO detect; video dùng BoT-SORT + GMC + ReID", "Track xe ổn định"],
        ["4. Plate", "Crop car/bus/truck/motorcycle", "YOLO plate, padding, lọc kích thước/vị trí", "BBox biển số"],
        ["5. OCR", "Crop biển số", "YOLO 31 ký tự, NMS, gom dòng, sắp thứ tự", "Chuỗi ký tự + confidence"],
        ["6. Aggregate", "Quan sát theo track/frame", "Kiểm tra định dạng VN, chọn/vote ứng viên", "PlateResult / unknown"],
        ["7. Publish", "Track + kết quả biển", "Render tùy chọn, JSON, thumbnail, REST API", "results.json, MP4/JPG, server records"],
    ])
    add_heading(doc, "2.1 Các khối chức năng", 2)
    add_table(doc, ["Khối logic", "Vai trò"], [
        ["Tiền xử lý dữ liệu", "Kiểm tra annotation, ánh xạ lớp, đổi polygon thành bbox và tạo dataset YOLO."],
        ["Huấn luyện", "Train/validate ba detector: phương tiện, biển số và ký tự."],
        ["Suy luận GPU", "Nạp model một lần, batching crop, profiling và xử lý thiếu bộ nhớ."],
        ["Tracking và tổng hợp", "Duy trì định danh xe, gom quan sát OCR và chọn kết quả cuối."],
        ["Tích hợp dịch vụ", "Tải dữ liệu, xếp hàng job, inference và công bố kết quả qua HTTP."],
        ["Tối ưu triển khai", "Export, tạo manifest và kiểm tra engine TensorRT."],
    ])

    add_heading(doc, "3. Chuẩn bị môi trường", 1)
    add_heading(doc, "3.1 Môi trường đã quan sát", 2)
    add_table(doc, ["Thành phần", "Giá trị"], [
        ["OS", "Windows / PowerShell"], ["Python", "3.11.9"],
        ["GPU", "NVIDIA GeForce RTX 3060 Ti, 8192 MiB"], ["Driver", "610.88"],
        ["PyTorch", "2.6.0+cu124; CUDA runtime 12.4; CUDA available=True"],
        ["Ultralytics", "8.4.117"], ["OpenCV", "5.0.0"],
        ["NumPy / PyYAML", "2.4.6 / 6.0.3"],
    ])
    add_heading(doc, "3.2 Thành phần môi trường bắt buộc", 2)
    add_bullets(doc, [
        "Python 3.11 hoặc 3.12 trong virtual environment riêng.",
        "Ultralytics, PyTorch/CUDA, OpenCV, NumPy, PyYAML và thư viện gán track tuyến tính.",
        "FastAPI/Uvicorn cho dịch vụ; pytest/httpx cho kiểm thử; TensorRT chỉ cài trên máy GPU tương thích.",
        "Sau cài đặt, xác nhận CUDA khả dụng và phiên bản Ultralytics khớp với phiên bản dùng để tạo checkpoint.",
    ])

    add_heading(doc, "4. Chuẩn bị dữ liệu Mapillary → YOLO", 1)
    add_heading(doc, "4.1 Dữ liệu đầu vào bắt buộc", 2)
    add_table(doc, ["Thành phần logic", "Yêu cầu"], [
        ["Danh mục nhãn", "Có danh sách label Mapillary đầy đủ để đối chiếu tên lớp nguồn."],
        ["Train/validation", "Mỗi ảnh JPG có một annotation polygon cùng định danh; hai tập có ground truth."],
        ["Test", "Chứa ảnh để suy luận; bộ phát hành công khai không cung cấp ground truth."],
        ["Tính nhất quán", "Không trùng định danh giữa các split; ảnh đọc được và kích thước dương."],
    ])
    add_para(doc, "Bộ chuyển đổi xác minh danh mục nhãn và từng cặp ảnh–annotation. Chỉ ảnh JPG ở đúng tầng dữ liệu quy ước được tiếp nhận; không quét đệ quy để tránh lấy nhầm cache hoặc bản sao.")

    add_heading(doc, "4.2 Mapping class thực tế của no_group", 2)
    add_table(doc, ["YOLO ID", "Tên đích", "Mapillary source label"], [
        [0, "person", "human--person--individual; human--rider--bicyclist; human--rider--motorcyclist; human--rider--other-rider"],
        [1, "bicycle", "object--vehicle--bicycle"],
        [2, "bus", "object--vehicle--bus"],
        [3, "car", "object--vehicle--car"],
        [4, "motorcycle", "object--vehicle--motorcycle"],
        [5, "truck", "object--vehicle--truck"],
    ])
    add_note(doc, "No-group", "human--person--person-group không nằm trong SOURCE_TO_TARGET nên bị bỏ qua. Rider vẫn được map thành person, không map thành bicycle/motorcycle; phương tiện của rider chỉ có bbox riêng khi annotation chứa object--vehicle tương ứng.", LIGHT_BLUE)

    add_heading(doc, "4.3 Chuyển polygon thành bounding box", 2)
    add_para(doc, "Với tập đỉnh polygon P={(xi, yi)}, logic chuyển đổi lấy hình chữ nhật bao ngoài, giới hạn vào [0, W−1] × [0, H−1], loại box nhỏ hơn ngưỡng pixel, rồi chuẩn hóa sang YOLO xywh. Đây là đoạn biểu diễn tiêu biểu duy nhất cho xử lý dữ liệu Mapillary:")
    add_code(doc, "x_min = clamp(min(xi), 0, W-1)       x_max = clamp(max(xi), 0, W-1)\ny_min = clamp(min(yi), 0, H-1)       y_max = clamp(max(yi), 0, H-1)\nxc = (x_min + x_max) / (2W)          yc = (y_min + y_max) / (2H)\nw  = (x_max - x_min) / W             h  = (y_max - y_min) / H\nlabel line = <class_id> <xc> <yc> <w> <h>   # 8 chữ số thập phân")
    add_bullets(doc, [
        "Polygon được duyệt đệ quy nên chịu được nesting dư; điểm không hữu hạn bị bỏ.",
        "Cần tối thiểu ba điểm phân biệt; box suy biến hoặc ngoài ảnh sau clamp bị bỏ.",
        "Ảnh train/val không có target vẫn có file TXT rỗng để trở thành negative sample.",
        "Split test chỉ đặt ảnh, không tạo labels/test.",
    ])

    add_heading(doc, "4.4 Quy trình chuyển đổi an toàn", 2)
    add_numbered(doc, [
        "Chạy chế độ kiểm tra để xác minh cấu trúc nguồn, mapping lớp, split và vị trí output mà chưa ghi dữ liệu.",
        "Chuyển thử tối đa 20 ảnh mỗi split vào một output mới; kiểm tra ảnh, label và bbox trực quan.",
        "Khi smoke test đạt, chuyển toàn bộ dữ liệu vào một output mới và khóa manifest kết quả.",
    ])
    add_table(doc, ["Thiết lập", "Mặc định", "Ý nghĩa/rủi ro"], [
        ["Split", "train, val, test", "Có thể chọn một hay nhiều split; phần tử trùng được loại."],
        ["Giới hạn ảnh", "Toàn bộ", "Nên giới hạn 20 ảnh mỗi split khi smoke test."],
        ["Cách sao chép", "Hard link", "Nhanh, không nhân đôi dữ liệu nhưng source-output phải cùng volume."],
        ["Số worker", "Nhỏ hơn 8 hoặc số CPU", "Xử lý JSON và thao tác file đồng thời."],
        ["Kích thước box tối thiểu", "1 pixel", "Loại box quá nhỏ theo cả chiều rộng và chiều cao."],
        ["Cho phép output có sẵn", "Không", "Tái sử dụng có thể để lại ảnh/nhãn cũ không còn hợp lệ."],
        ["Chế độ ghi", "Tắt khi kiểm tra", "Chỉ bật sau khi kế hoạch và sample đã được xác minh."],
    ])
    add_note(doc, "An toàn output", "Output phải nằm ngoài dataset nguồn. Nếu output không rỗng, quy trình phải dừng mặc định. Chỉ tái sử dụng output sau khi đối soát dữ liệu cũ vì thao tác này không tự dọn các file thừa.", AMBER)

    add_heading(doc, "4.5 Cấu trúc output", 2)
    add_table(doc, ["Nhóm output", "Nội dung"], [
        ["Cấu hình YOLO", "Khai báo đường dẫn train/validation/test và đúng thứ tự sáu lớp."],
        ["Ảnh", "Ba split độc lập; giữ nguyên nội dung ảnh nguồn bằng hard link hoặc copy."],
        ["Nhãn", "Train và validation có label YOLO normalized; ảnh âm có label rỗng."],
        ["Manifest", "Nguồn, thời điểm UTC, mapping lớp, số ảnh/box và thiết lập chuyển đổi."],
    ])
    add_para(doc, "Label và metadata được ghi qua vùng tạm rồi thay thế nguyên tử để tránh output dở dang.")

    add_heading(doc, "4.6 Dataset v2/no-group đã tạo", 2)
    add_table(doc, ["Split", "Ảnh", "Label TXT", "BBox", "Negative", "Ghi chú"], [
        ["train", "18.000", "18.000", "218.044", "619", "Có ground truth"],
        ["val", "2.000", "2.000", "24.022", "75", "Có ground truth"],
        ["test", "5.000", "0", "0", "—", "Không public ground truth"],
        ["Tổng train+val", "20.000", "20.000", "242.066", "694", "Dùng train/validation"],
    ])
    doc.add_picture(str(class_chart), width=Inches(6.7))
    add_caption(doc, "Hình 1 — Phân bố class của dataset Mapillary sáu lớp no-group theo manifest chuyển đổi")
    add_table(doc, ["Class", "Số bbox", "Tỷ lệ"], [
        ["person", "67.216", "27,77%"], ["bicycle", "7.167", "2,96%"],
        ["bus", "4.904", "2,03%"], ["car", "148.817", "61,48%"],
        ["motorcycle", "6.300", "2,60%"], ["truck", "7.662", "3,17%"],
    ])
    add_note(doc, "Class imbalance", "car chiếm khoảng 61,5%, trong khi bus chỉ khoảng 2,0%. Cần xem metric theo từng class, không chỉ mAP tổng; cân nhắc sampling/augmentation hoặc bổ sung dữ liệu miền Việt Nam.", AMBER)
    add_note(doc, "Dấu vết dataset cũ", "Một bản chuyển đổi cũ có manifest 18.000/2.000 ảnh nhưng inventory thực tế là 22.050/4.000 ảnh. Đây là dấu hiệu file dư khi tái sử dụng output; không dùng bản này để tái lập train trước khi đối soát.", RED)

    add_heading(doc, "4.7 Kiểm tra chất lượng trước train", 2)
    add_para(doc, "Trước khi train, dùng chức năng validation của Ultralytics trên một model YOLO nhỏ để xác nhận framework đọc được dataset và tạo đúng biểu đồ batch/label.")
    add_bullets(doc, [
        "Đếm ảnh và label theo split; train/val phải 1:1 theo stem, test không cần label.",
        "Parse từng dòng: đúng 5 trường; class 0..5; bốn tọa độ hữu hạn trong [0,1]; w,h > 0.",
        "Visualize ngẫu nhiên bbox, đặc biệt ảnh biên, polygon dài/méo và negative sample.",
        "Đối chiếu manifest chuyển đổi; lưu hash logic chuyển đổi và cấu hình dữ liệu cùng experiment.",
        "Kiểm tra license/điều kiện sử dụng Mapillary Vistas và Ultralytics trước phân phối thương mại.",
    ])

    add_heading(doc, "5. Huấn luyện object detector", 1)
    add_heading(doc, "5.1 Các experiment Mapillary tìm thấy", 2)
    add_table(doc, ["Thử nghiệm", "imgsz / batch", "Dữ liệu", "Epoch ghi nhận", "Best mAP50 / mAP50-95"], [
        ["A", "640 / 12", "Có person-group; dùng 22,5% dữ liệu", "91", "0,45978 / 0,29503"],
        ["B", "640 / 12", "Sáu lớp no-group", "6", "0,39939 / 0,24435"],
        ["C", "1280 / 2", "Sáu lớp no-group; không augmentation", "9", "0,53466 / 0,36238"],
        ["D", "1280 / 2", "Resume thử nghiệm C; không augmentation", "29", "0,54410 / 0,35595"],
    ])
    add_para(doc, "Giá trị trong bảng là điểm tốt nhất theo mAP50-95 của từng thử nghiệm, không mặc định là epoch cuối. Thử nghiệm D tạo checkpoint production; metadata ghi epoch=15 theo chỉ số zero-based, tương ứng epoch 16 khi báo cáo.")
    doc.add_picture(str(result_chart), width=Inches(6.7))
    add_caption(doc, "Hình 2 — Metric validation của giai đoạn train thứ hai; checkpoint production chọn tại epoch 16")

    add_heading(doc, "5.2 Cấu hình production đã xác minh", 2)
    add_table(doc, ["Nhóm", "Giá trị chính"], [
        ["Model/data", "yolo26l.pt → Mapillary v2/no-group; detect; 6 class"],
        ["Train", "epochs=40 (resume), imgsz=1280, batch=2, workers=4, AMP=true"],
        ["Tái lập", "seed=42, deterministic=true, tự chọn thiết bị trong giai đoạn thứ hai"],
        ["Optimizer/LR", "optimizer=auto, lr0=0,01, lrf=0,01, momentum=0,937, weight_decay=0,0005, cos_lr=true"],
        ["Loss", "box=7,5; cls=0,5; cls_pw=0,25; dfl=1,5"],
        ["Augmentation giai đoạn 2", "Toàn bộ HSV/geometric/mosaic/mixup/copy-paste = 0; close_mosaic=0"],
        ["Best validation", "precision=0,70354; recall=0,50169; mAP50=0,54410; mAP50-95=0,35595"],
        ["Checkpoint production", "SHA-256 254c62efdb496e8415b28abe64dc3b67f51134d7cef167b91657faddf4377853"],
    ])

    add_heading(doc, "5.3 Lệnh train mới có thể tái lập", 2)
    add_para(doc, "Đoạn dưới tái lập các tham số chính của nhánh 1280/no-augmentation trên một run mới. Không dùng resume để tránh phụ thuộc checkpoint lịch sử:")
    add_code(doc, r'''
from ultralytics import YOLO

model = YOLO("<base-checkpoint>")
model.train(
    data="<mapillary-6-class-config>",
    project="<experiment-output>",
    name="mapillary_6class_1280_repro",
    epochs=40, patience=0, imgsz=1280, batch=2,
    device=0, workers=4, amp=True, cache=False,
    seed=42, deterministic=True, optimizer="auto", cos_lr=True,
    lr0=0.01, lrf=0.01, momentum=0.937, weight_decay=0.0005,
    box=7.5, cls=0.5, cls_pw=0.25, dfl=1.5,
    hsv_h=0.0, hsv_s=0.0, hsv_v=0.0, degrees=0.0,
    translate=0.0, scale=0.0, shear=0.0, perspective=0.0,
    flipud=0.0, fliplr=0.0, mosaic=0.0, mixup=0.0,
    cutmix=0.0, copy_paste=0.0, erasing=0.0,
    val=True, plots=True,
)
''')
    add_para(doc, "Thực thi trực tiếp đoạn lệnh bằng Python trong môi trường huấn luyện đã chuẩn bị.")
    add_note(doc, "Tái lập tuyệt đối", "Production thực tế được resume từ checkpoint cuối của giai đoạn trước, vì vậy train mới từ checkpoint nền có thể không tạo metric/hash giống hệt. Muốn tiếp tục đúng lịch sử, dùng YOLO(checkpoint).train(resume=True) và luôn sao lưu run trước khi resume.", AMBER)

    add_heading(doc, "5.4 Theo dõi, resume và đánh giá", 2)
    add_code(doc, r'''
# Resume đúng checkpoint gần nhất
from ultralytics import YOLO
YOLO("<latest-checkpoint>").train(resume=True)

# Validation độc lập trên best.pt
from ultralytics import YOLO
m = YOLO("<best-checkpoint>")
m.val(data="<mapillary-6-class-config>",
      split="val", imgsz=1280, batch=2, device=0, plots=True)
''')
    add_bullets(doc, [
        "Dùng best.pt cho deployment; last.pt dành cho resume.",
        "Theo dõi results.csv, results.png, confusion matrix, PR/F1 curve và ảnh val prediction.",
        "Báo cáo metric per-class và test trên video miền đích Việt Nam; Mapillary val không thay thế acceptance test nghiệp vụ.",
        "Theo dõi VRAM; với GPU 8 GB, imgsz=1280 đang dùng batch=2. Nếu OOM, giảm batch trước khi giảm độ phân giải.",
        "Ghi lại Ultralytics/PyTorch/CUDA, data hash, code hash, seed và checkpoint SHA-256.",
    ])

    add_heading(doc, "5.5 Đóng gói checkpoint", 2)
    add_para(doc, "Chọn checkpoint có metric validation tốt nhất, sao chép vào kho model theo tên có version và lưu SHA-256. Sau đó nạp lại model để kiểm tra task=detect cùng class order chính xác: [person, bicycle, bus, car, motorcycle, truck]. Hệ thống chấp nhận cả thứ tự bus/truck của Mapillary, thứ tự truck/bus của biến thể khác, bộ 4 vehicle class hoặc COCO80; lớp phải được tra theo tên thay vì suy luận từ ID cố định.")

    add_heading(doc, "5.6 Huấn luyện model phát hiện biển số", 2)
    add_para(doc, "Model này nhận crop phương tiện từ object detector và trả bbox biển số. Tài nguyên hiện có gồm dataset một lớp và hai dòng checkpoint: YOLO11s được train trên dữ liệu nội bộ, còn YOLO11l Morsetech đang được dùng trong production.")

    add_heading(doc, "5.6.1 Cấu trúc dữ liệu", 3)
    add_code(doc, r'''
data\datasets\vietnamese_license_plates_franceto\
├── vietnamese-license-plates-v1.zip
└── splits\
    ├── data.yaml
    ├── train\
    │   ├── images\*.jpg|*.png
    │   └── labels\*.txt
    ├── val\
    │   ├── images\*.jpg|*.png
    │   └── labels\*.txt
    └── test\
        ├── images\*.jpg|*.png
        └── labels\*.txt
''')
    add_table(doc, ["Split", "Ảnh/label", "BBox biển số", "Ảnh âm"], [
        ["train", "2.036 / 2.036", "2.713", "0"],
        ["val", "146 / 146", "191", "0"],
        ["test", "73 / 73", "94", "0"],
        ["Tổng", "2.255 / 2.255", "2.998", "0"],
    ])
    add_para(doc, "Mỗi label theo YOLO detection: class_id xc yc w h, normalized trong [0,1]. Dataset nguồn có đúng một class và data.yaml gốc khai báo nc: 1, names: ['Bien-so']; đường dẫn train/val/test tương đối với thư mục splits.")
    add_code(doc, r'''
# splits/data.yaml gốc
train: train/images
val: val/images
test: test/images
nc: 1
names: ['Bien-so']
''')
    add_note(doc, "Contract class", "Không train trực tiếp bằng tên Bien-so nếu checkpoint sẽ nạp vào pipeline hiện tại. validate_model_contract() chỉ chấp nhận một class tên plate hoặc License_Plate. Notebook cũ đã xử lý đúng bằng cách tạo runtime YAML đổi ID 0 thành plate, không cần sửa file label.", RED)
    add_code(doc, r'''
# data.yaml dùng khi train để checkpoint tương thích pipeline
path: data/datasets/vietnamese_license_plates_franceto/splits
train: train/images
val: val/images
test: test/images
names:
  0: plate
''')

    add_heading(doc, "5.6.2 Cấu hình train đã kiểm chứng", 3)
    add_para(doc, "Cấu hình thử nghiệm trước đây dùng Ultralytics 8.4.117, kiểm tra đủ 2.255 ảnh/2.998 bbox, chuẩn hóa tên class thành plate, hỗ trợ train mới hoặc resume và đánh giá riêng val/test.")
    add_table(doc, ["Tham số", "Giá trị"], [
        ["Model", "yolo11s.pt; pretrained=true"],
        ["Task / class", "detect; 1 class: plate"],
        ["imgsz / epochs / patience", "640 / 100 / 25"],
        ["batch", "0,70 AutoBatch (~70% VRAM); checkpoint local thực tế lưu batch=16"],
        ["device / workers / AMP", "0 / min(4, CPU), checkpoint dùng 2 / true"],
        ["optimizer / scheduler", "auto / cos_lr=true"],
        ["seed / deterministic", "42 / true"],
        ["save", "save=true; save_period=10; plots=true; exist_ok=false"],
        ["mosaic / close_mosaic / mixup", "1,0 / 10 / 0,05"],
        ["flip", "fliplr=0,5; flipud=0"],
        ["geometric", "degrees=3; translate=0,10; scale=0,50; perspective=0,0005"],
        ["HSV", "hsv_h=0,015; hsv_s=0,70; hsv_v=0,40"],
        ["Loss/default", "box=7,5; cls=0,5; dfl=1,5; weight_decay=0,0005"],
    ])
    add_code(doc, r'''
from ultralytics import YOLO

model = YOLO("yolo11s.pt")
model.train(
    data=r"data\datasets\vietnamese_license_plates_franceto\splits\data_runtime.yaml",
    project=r"runs\train", name="yolo11s_vietnamese_plate",
    epochs=100, patience=25, imgsz=640, batch=0.70,
    device=0, workers=4, pretrained=True, amp=True,
    optimizer="auto", cos_lr=True,
    close_mosaic=10, mosaic=1.0, mixup=0.05,
    fliplr=0.5, flipud=0.0, degrees=3.0, translate=0.10,
    scale=0.50, perspective=0.0005,
    hsv_h=0.015, hsv_s=0.70, hsv_v=0.40,
    seed=42, deterministic=True, save=True, save_period=10,
    plots=True, exist_ok=False,
)
''')
    add_para(doc, "Đánh giá checkpoint tốt nhất trên cả val và test:")
    add_code(doc, r'''
best = YOLO(r"runs\train\yolo11s_vietnamese_plate\weights\best.pt")
for split in ("val", "test"):
    best.val(data=r"data\datasets\vietnamese_license_plates_franceto\splits\data_runtime.yaml",
             split=split, imgsz=640, batch=16, device=0, workers=4, plots=True)
''')

    add_heading(doc, "5.6.3 Checkpoint hiện có và lựa chọn production", 3)
    add_table(doc, ["Checkpoint", "Nguồn/cấu hình", "Metric đã lưu", "Vai trò"], [
        ["plate__yolo11s__nhandienbienso-local.pt", "Notebook local; YOLO11s; 100 epoch; batch 16; imgsz 640; class plate", "mAP50=0,98789; mAP50-95=0,70216", "Checkpoint tái lập được từ dataset local"],
        ["plate__yolo11l__morsetech-huggingface-v1l.pt", "Metadata: YOLO11l; dataset LPR Detection bên ngoài; 300 epoch; patience 15; batch 16; class License_Plate", "precision=0,98326; recall=0,95945; mAP50=0,98111; mAP50-95=0,73178", "Checkpoint production hiện hành"],
    ])
    add_para(doc, "Checkpoint production YOLO11l không được train từ dataset Franceto nằm trên máy; dataset gốc mà metadata checkpoint trỏ tới không có trong .. Nếu cần tái train hoàn toàn bằng dữ liệu local, dùng notebook/config YOLO11s ở trên hoặc đổi MODEL_WEIGHTS sang yolo11l.pt sau khi xác nhận VRAM/batch.")
    add_para(doc, "SHA-256: local YOLO11s = d2e00f3ca7842e8aa9113b3f27a748d9ca1b0c0873830b8d8bc7383a3af560cf; production YOLO11l = f3d25e066e4ff41c64c2bcbf4fd35fa85abaad5a37769b61c804de8f3291ff2c.")

    add_heading(doc, "5.7 Huấn luyện model phát hiện ký tự/đọc biển số", 2)
    add_para(doc, "Đây là character detector: input là crop biển số, output là bbox và class của từng ký tự. Việc biến các detection thành chuỗi không nằm trong model train; khối hậu xử lý thực hiện khử overlap, gom một/hai dòng, sắp xếp, chuẩn hóa và kiểm tra cú pháp Việt Nam khi inference.")

    add_heading(doc, "5.7.1 Cấu trúc dữ liệu", 3)
    add_code(doc, r'''
data\datasets\dataset_number_plate\
├── data.yaml
├── images\
│   ├── train\*.jpg    # 2.560 ảnh (+ 2.560 .npy cache)
│   ├── val\*.jpg      #   548 ảnh (+   548 .npy cache)
│   └── test\*.jpg     #   550 ảnh
└── labels\
    ├── train\*.txt    # 21.662 bbox ký tự
    ├── val\*.txt      #  4.653 bbox ký tự
    └── test\*.txt     #  4.661 bbox ký tự
''')
    add_table(doc, ["Split", "Ảnh JPG", "Label TXT", "BBox ký tự", "Trung bình bbox/ảnh"], [
        ["train", "2.560", "2.560", "21.662", "8,46"],
        ["val", "548", "548", "4.653", "8,49"],
        ["test", "550", "550", "4.661", "8,47"],
        ["Tổng", "3.658", "3.658", "30.976", "8,47"],
    ])
    add_note(doc, "File .npy", "Các file .npy trong images/train và images/val là cache ảnh do cache=disk sinh ra, không phải ảnh/nhãn bổ sung. Khi kiểm kê dataset phải đếm theo extension ảnh hợp lệ; không báo nhầm 5.120 ảnh train hoặc 1.096 ảnh val.", LIGHT_BLUE)
    add_para(doc, "Mỗi dòng label vẫn là class_id xc yc w h, nhưng bbox bao từng ký tự thay vì bao toàn biển. Một ảnh thường có 7–10 dòng label. Split phải được thực hiện theo ảnh/biển gốc trước augmentation để tránh cùng biển xuất hiện ở cả train và val/test.")

    add_heading(doc, "5.7.2 Class mapping bắt buộc", 3)
    add_table(doc, ["ID", "Class", "ID", "Class", "ID", "Class"], [
        ["0–9", "0 1 2 3 4 5 6 7 8 9", "10–19", "A B C D E F G H K L", "20–30", "M N P R S T U V X Y Z"],
    ])
    add_code(doc, r'''
names:
  0: '0'   # ... 1..9 tương ứng chữ số
  10: A
  11: B
  12: C
  13: D
  14: E
  15: F
  16: G
  17: H
  18: K
  19: L
  20: M
  21: N
  22: P
  23: R
  24: S
  25: T
  26: U
  27: V
  28: X
  29: Y
  30: Z
''')
    add_note(doc, "Không được đổi thứ tự", "Pipeline kiểm tra tuple class chính xác 0123456789ABCDEFGHKLMNPRSTUVXYZ. Chỉ cần đổi một ID hoặc thêm class là checkpoint bị từ chối. Các chữ I, J, O, Q, W không có trong bộ 31 class hiện tại.", RED)
    add_para(doc, "Phân bố ký tự lệch mạnh: các chữ số có 1.800–3.951 bbox/class, trong khi R chỉ có 26, Y 34, Z 35, N 63 và G 67. Metric tổng rất cao có thể che AP thấp của ký tự hiếm; cần xem per-class AP/confusion và bổ sung mẫu hiếm khi retrain.")

    add_heading(doc, "5.7.3 Cấu hình train thực tế YOLO11l", 3)
    add_para(doc, "Nguồn tham số là metadata của run huấn luyện và checkpoint ký tự đã được kiểm chứng.")
    add_table(doc, ["Tham số", "Giá trị thực tế"], [
        ["Model / task", "yolo11l.pt / detect; pretrained=true"],
        ["Data", "Dataset ký tự biển số; 31 class"],
        ["epochs / patience", "100 / 100"],
        ["imgsz / batch", "640 / 10"],
        ["device / workers", "0 / 8"],
        ["cache", "disk"],
        ["AMP / deterministic / seed", "true / true / 0"],
        ["optimizer / scheduler", "auto / cos_lr=false"],
        ["LR", "lr0=0,01; lrf=0,01; momentum=0,937; weight_decay=0,0005; warmup=3 epoch"],
        ["Loss", "box=7,5; cls=0,5; cls_pw=0; dfl=1,5"],
        ["Augmentation", "HSV 0,015/0,7/0,4; translate=0,1; scale=0,5; fliplr=0,5; mosaic=1,0; mixup=0"],
        ["Khác", "close_mosaic=10; rect=false; max_det=300; val/plots=true"],
    ])
    add_note(doc, "Giá trị batch", "Tên artifact cũ gợi ý batch 16 nhưng metadata thực tế ghi batch=10. Khi tái lập phải dùng batch=10; không suy luận tham số từ tên artifact.", AMBER)
    add_code(doc, r'''
from ultralytics import YOLO

model = YOLO("yolo11l.pt")
model.train(
    data=r"data\datasets\dataset_number_plate\data.yaml",
    project=r"runs\train", name="plate_char_yolo11l_repro",
    epochs=100, patience=100, imgsz=640, batch=10,
    device=0, workers=8, cache="disk", pretrained=True, amp=True,
    optimizer="auto", cos_lr=False,
    lr0=0.01, lrf=0.01, momentum=0.937, weight_decay=0.0005,
    box=7.5, cls=0.5, dfl=1.5,
    hsv_h=0.015, hsv_s=0.7, hsv_v=0.4,
    degrees=0.0, translate=0.1, scale=0.5,
    fliplr=0.5, flipud=0.0, mosaic=1.0, mixup=0.0,
    close_mosaic=10, seed=0, deterministic=True,
    val=True, plots=True, exist_ok=False,
)
''')
    add_heading(doc, "5.7.4 Kết quả và checkpoint", 3)
    add_table(doc, ["Hạng mục", "Giá trị"], [
        ["Run", "plate_char_yolo11l_b16-2; đủ 100 epoch"],
        ["Best epoch theo mAP50-95", "90"],
        ["Best precision / recall", "0,98296 / 0,98416"],
        ["Best mAP50 / mAP50-95", "0,99182 / 0,98929"],
        ["Production checkpoint", "Checkpoint ký tự đã đóng gói và kiểm tra class contract"],
        ["SHA-256", "81ae55228ed8f50d07f34e0c8672e08237174bf172cc022fd582bdc9f9d55453"],
    ])
    add_code(doc, r'''
best = YOLO(r"runs\train\plate_char_yolo11l_b16-2\weights\best.pt")
best.val(data=r"data\datasets\dataset_number_plate\data.yaml",
         split="val", imgsz=640, batch=10, device=0, workers=8, plots=True)
''')
    add_para(doc, "Sau validation, test end-to-end bằng crop biển thật. Model chỉ trả ký tự rời; acceptance cần đo thêm exact plate accuracy, character edit distance, tỷ lệ valid-format và unknown rate sau hậu xử lý/tổng hợp, không chỉ mAP detector.")

    add_heading(doc, "6. Inference: thiết kế và luồng xử lý", 1)
    add_heading(doc, "6.1 Contract ba model", 2)
    add_table(doc, ["Role", "Checkpoint production", "Contract"], [
        ["object", "Checkpoint YOLO26l production", "detect; 6 class theo Mapillary. Inference nghiệp vụ giữ 4 class xe."],
        ["plate", "plate__yolo11l__morsetech-huggingface-v1l.pt", "detect; một class License_Plate (hoặc plate)."],
        ["characters", "character__yolo11l__plate_char_b16.pt", "detect; đúng 31 class 0123456789ABCDEFGHKLMNPRSTUVXYZ."],
    ])
    add_para(doc, "Khối nạp model kiểm tra artifact tồn tại, xác minh task/class contract, tính SHA-256 và lưu metadata vào output. Chế độ chỉ phát hiện biển số không nạp model ký tự.")

    add_heading(doc, "6.2 Luồng ảnh", 2)
    add_numbered(doc, [
        "Đọc ảnh BGR bằng OpenCV; dừng nếu file thiếu hoặc decode rỗng.",
        "Object YOLO chạy trên ảnh gốc; chỉ giữ car, motorcycle, bus, truck.",
        "Mỗi object được gán ID tuần tự (ảnh không có temporal tracking).",
        "Crop xe có padding; plate YOLO chạy batch trên crop xe.",
        "Plate được map bbox về full frame, lọc kích thước/vị trí và gán về track xe.",
        "Character YOLO chạy batch trên crop biển; khử ký tự chồng lấn, gom dòng, sắp xếp trái→phải, chuẩn hóa text và kiểm tra format Việt Nam.",
        "Ghi atomically annotated.jpg và results.json; lỗi sẽ dọn partial output.",
    ])

    add_heading(doc, "6.3 Luồng video hai pass", 2)
    add_numbered(doc, [
        "Pass 1 đọc/prefetch frame; mỗi frame_stride chạy object model.track(persist=True).",
        "BoT-SORT dùng sparseOptFlow GMC và ReID để duy trì track khi camera di chuyển; class của track được vote theo tổng confidence.",
        "Tập frame chờ được flush theo microbatch_frames; plate/character crops được flatten thành batch để tận dụng GPU.",
        "Aggregator nhận toàn bộ track detection và OCR observation, tạo quyết định toàn cục cho từng track/biển.",
        "Nếu save_video=true, Pass 2 đọc lại video và render quyết định cuối lên toàn bộ quãng track. MP4 không giữ audio.",
        "Publish results.json và performance.json bằng replace atomically; reset tracker sau mỗi video.",
    ])
    add_para(doc, "Đoạn giả mã tiêu biểu dưới đây tóm tắt phần logic local quan trọng nhất mà không phụ thuộc cấu trúc file triển khai:")
    add_code(doc, r'''
models = load_models_once()
for frame_batch in prefetch(video):
    vehicles = detect_and_track(models.object, frame_batch)
    plate_crops = crop_valid_regions(frame_batch, vehicles)
    plates = batch_detect(models.plate, plate_crops)
    characters = batch_detect(models.characters, crop_plates(plates))
    observations.extend(read_and_validate(characters, vehicles))

result = temporal_consensus(observations)
publish_atomically(result)
''')
    add_note(doc, "Hiệu năng", "Prefetch chỉ chồng decode với inference. Bản API GPU thêm ba lane để download video N+1 và publish N−1 song song với GPU xử lý N; inference vẫn chỉ có một lane để tránh tranh VRAM.", LIGHT_BLUE)

    add_heading(doc, "6.4 Plate OCR và consensus", 2)
    add_bullets(doc, [
        "Chỉ scan track thuộc bus/car/motorcycle/truck; plate.scan_every_n_frames kiểm soát tần suất.",
        "Vehicle crop và plate crop được padding theo tỷ lệ, clamp vào frame/crop.",
        "Plate candidate được lọc theo min_width=24, min_height=8, vị trí hợp lệ trong xe và loại overlap/deduplicate.",
        "Ký tự có confidence thấp hơn aggregation.min_character_confidence=0,35 không tạo kết quả được chấp nhận.",
        "Parser xử lý biển một hoặc hai dòng, normalize và kiểm tra cú pháp biển số Việt Nam theo vehicle class.",
        "Temporal aggregator ưu tiên chuỗi hợp lệ, tổng hợp observation toàn track, xử lý track trùng/không chồng thời gian và sinh accepted hoặc unknown.",
        "Plate-only aggregator trả note=DETECTED và confidence plate trung bình, không chạy OCR.",
    ])

    add_heading(doc, "6.5 Cấu hình production GPU", 2)
    add_table(doc, ["Section", "Giá trị mặc định đáng chú ý"], [
        ["runtime", "device=0; frame_stride=1; save_video=false; fp16; prefetch=8; microbatch=4; profile=true"],
        ["object", "imgsz=1280; conf=0,25 (cấu hình thử nghiệm: 0,10); iou=0,70; max_det=300"],
        ["plate", "imgsz=640; conf=0,25; iou=0,50; vehicle/plate padding=0,10; batch=8; rect=false"],
        ["characters", "imgsz=640; conf=0,25; iou=0,50; batch=8; rect=false"],
        ["aggregation", "min_character_confidence=0,35; min_track_duration_seconds=0,5 trong default"],
        ["tracker", "BoT-SORT; track_buffer=60; GMC sparseOptFlow; ReID auto; proximity=0,50; appearance=0,80"],
    ])
    add_para(doc, "Mọi đường dẫn tương đối trong cấu hình được resolve theo vị trí của cấu hình, không phụ thuộc thư mục làm việc hiện tại.")

    add_heading(doc, "7. Vận hành inference", 1)
    add_heading(doc, "7.1 Kiểm tra trước khi chạy", 2)
    add_bullets(doc, [
        "Xác minh cấu hình, checkpoint, class contract, CUDA và quyền đọc/ghi bằng chế độ dry run.",
        "Chạy bộ test unit/smoke; test tích hợp cần model thật, codec và GPU tương thích.",
        "Chỉ bắt đầu inference khi output nằm ngoài vùng input và không có tiến trình khác giữ GPU lock.",
    ])
    add_heading(doc, "7.2 Các chế độ đầu vào", 2)
    add_table(doc, ["Chế độ", "Input", "Hành vi"], [
        ["Ảnh", "Một ảnh hợp lệ", "Phát hiện xe/biển/ký tự một lần; có thể lưu crop và ảnh chú thích."],
        ["Video", "Video local hoặc đã tải về", "Tracking theo thời gian, consensus toàn track và tùy chọn render video."],
        ["Chỉ phát hiện biển", "Ảnh hoặc video", "Bỏ model ký tự/OCR; trả vị trí biển và trạng thái DETECTED."],
        ["Dịch vụ", "Job chứa định danh và URL", "Xếp hàng, tải dữ liệu, inference, upload thumbnail và submit kết quả."],
    ])
    add_heading(doc, "7.3 Tái sử dụng model cho nhiều video", 2)
    add_para(doc, "Worker GPU production tạo bộ model một lần và giữ ba model trong VRAM. Không tạo lại model cho từng job nếu throughput quan trọng. Tuy vậy chỉ chạy một inference lane trên cùng GPU; cơ chế khóa tiến trình ngăn hai worker dùng GPU đồng thời.")

    add_heading(doc, "8. Output và schema", 1)
    add_heading(doc, "8.1 Thư mục run", 2)
    add_code(doc, r'''
runs\<source-stem>_<UTC-run-id>\
├── results.json
├── performance.json       # khi runtime.profile=true
├── annotated.mp4          # khi --save-video / save_video=true
├── annotated.jpg          # mode ảnh
└── crops\                 # khi --save-crops
''')
    add_para(doc, "Output video được verify lại về khả năng mở, kích thước, FPS và số frame. Khi lỗi/KeyboardInterrupt, partial JSON/video và crops của run bị dọn; code không recursive-delete run nếu có file lạ.")
    add_heading(doc, "8.2 Payload nghiệp vụ rút gọn", 2)
    add_code(doc, r'''
[
  {
    "object_id": 17,
    "class": "car",
    "note": "29E08073",
    "color": "#46DC46",
    "start_time_ms": 20600,
    "detect_time_ms": 20840,
    "end_time_ms": 21520,
    "thumbnail": "uploads/ai_events/17.jpg",
    "detections": [
      {"time_ms": 20600, "conf": 0.86,
       "bbox": [388.4, 140.0, 467.9, 181.0]}
    ]
  }
]
''')
    add_table(doc, ["Trường", "Kiểu", "Ý nghĩa"], [
        ["object_id", "int", "ID/canonical ID trong một video."],
        ["class", "string", "car, motorcycle, bus hoặc truck."],
        ["note", "string", "Biển normalized; unknown; hoặc DETECTED ở plate-only."],
        ["color", "#RRGGBB", "Màu nghiệp vụ đồng bộ player/thumbnail/video."],
        ["start/detect/end_time_ms", "int", "Khoảng xuất hiện và thời điểm best thumbnail."],
        ["thumbnail", "string", "Path/URL ảnh sau upload."],
        ["detections", "array", "Mỗi detection gồm time_ms, object confidence và bbox xyxy pixel."],
    ])
    add_heading(doc, "8.3 performance.json", 2)
    add_para(doc, "Gồm source_video, device, precision, frames_processed/inference_frames, elapsed/effective_fps, prefetch/microbatch, wall time theo stage và thống kê calls/images/batch_sizes theo model. object wall time bao gồm tracking. Dùng file này để so sánh cấu hình; không dùng effective FPS đơn lẻ khi video/codec khác nhau.")

    add_heading(doc, "9. TensorRT", 1)
    add_heading(doc, "9.1 Export và validate", 2)
    add_numbered(doc, [
        "Trên đúng máy deployment, nạp từng checkpoint và export engine FP16/dynamic với workspace phù hợp VRAM.",
        "Ghi manifest gồm checksum nguồn, phiên bản Python/Ultralytics/PyTorch/CUDA/TensorRT, GPU và tham số build.",
        "Nạp lại từng engine, đối chiếu manifest rồi chạy inference mẫu để xác nhận shape và class contract.",
        "Chạy dry run toàn pipeline, sau đó regression test kết quả PT và TensorRT trước rollout.",
    ])
    add_bullets(doc, [
        "Engine được build FP16, dynamic; object thường batch=1, plate/character batch=8 theo export spec.",
        "Engine phụ thuộc GPU/driver/TensorRT môi trường đích; build trên chính máy deployment.",
        "Worker mới từ chối engine thiếu manifest hoặc manifest không khớp source/checksum/build settings.",
        "Object TensorRT dùng checkpoint ReID riêng cho tracker.",
        "FP16/TensorRT có thể lệch nhỏ confidence, NMS và track; phải regression test JSON/recall trước rollout.",
    ])

    add_heading(doc, "10. Worker và tích hợp API", 1)
    add_heading(doc, "10.1 Ba chế độ chạy", 2)
    add_table(doc, ["Chế độ", "Cách kích hoạt", "Mục đích"], [
        ["One-shot pull", "Giới hạn số video cần lấy", "Lấy pending list và xử lý tối đa N video."],
        ["Watch", "Bật chế độ theo dõi", "Poll liên tục; chu kỳ mặc định 2 giây."],
        ["Local push API", "Bật HTTP server và chọn cổng", "Nhận POST /v1/jobs và quản lý hàng đợi SQLite."],
    ])
    add_para(doc, "Các giá trị URL dịch vụ, GPU, credential và cổng phải được cấp qua cấu hình môi trường/secret store; luôn chạy dry run trước khi worker gọi hoặc cập nhật server.")
    add_heading(doc, "10.2 Vòng đời job", 2)
    add_numbered(doc, [
        "Login/refresh token và lấy pending video hoặc nhận POST /v1/jobs.",
        "Đánh dấu ai_status=1; tải video vào khu vực làm việc.",
        "Inference bằng model resident trên GPU; tạo result và chọn best frame/thumbnail.",
        "Upload thumbnail cho từng event; chuyển payload về schema server.",
        "Submit toàn bộ kết quả; server chuyển ai_status=2. Nếu lỗi xác định, đánh dấu ai_status=3.",
    ])
    add_para(doc, "Local API trả 202 cho job mới; cùng media_recordid đang queued/running/succeeded được idempotent trả job cũ. Job failed có thể tạo attempt mới. Trạng thái gồm queued, running, succeeded và failed; trạng thái bền vững được lưu trong SQLite.")
    add_heading(doc, "10.3 Endpoint local", 2)
    add_code(doc, r'''
POST /v1/jobs
{"media_recordid": 27922, "url": "http://<server>/uploads/videos/example.mp4",
 "file_name": "example.mp4", "cameraid": 1769}

GET /v1/jobs/{job_id}
GET /health
GET /docs
''')
    add_note(doc, "Bảo mật bắt buộc", "Mã nguồn hiện có username/password nội bộ hard-code và local API không có application authentication. Cần chuyển secret sang environment/secret store, rotate credential đã lộ trong repository, không ghi log token, và giới hạn firewall TCP 8000 theo IP/VPN trước production.", RED)

    add_heading(doc, "11. Kiểm thử và tiêu chí nghiệm thu", 1)
    add_heading(doc, "11.1 Test tự động", 2)
    add_para(doc, "Bộ test tự động bao phủ contract cấu hình/model, smoke ảnh/video, aggregation, OCR, microbatch/OOM retry, TensorRT và API/worker. Chạy test theo hai nhóm lõi suy luận và tích hợp dịch vụ; slow/integration test cần checkpoint thật, codec, CUDA và có thể cần network.")
    add_heading(doc, "11.2 Gate trước phát hành", 2)
    add_table(doc, ["Gate", "Điều kiện đạt"], [
        ["Data", "Manifest khớp số file; không stale; sample visualization đúng; không class ID ngoài 0..5."],
        ["Model", "task=detect; class contract đúng; hash được ghi; val per-class đạt baseline."],
        ["Ảnh", "Sinh annotated.jpg/results.json; bbox nằm trong ảnh; OCR/unknown đúng logic."],
        ["Video", "Không rò track ID giữa video; frame count/FPS hợp lệ; JSON timestamp tăng hợp lý."],
        ["Hiệu năng", "Không OOM trên video acceptance; effective FPS và VRAM trong SLA."],
        ["API", "Idempotency; retry failed; token refresh; upload/submit; trạng thái 1→2 hoặc 3."],
        ["TensorRT", "Manifest hợp lệ; regression precision/recall và output schema so với PT."],
        ["Bảo mật", "Không hard-code secret; firewall/auth; quyền đọc weight và ghi runs tối thiểu."],
    ])

    add_heading(doc, "12. Sự cố thường gặp", 1)
    add_table(doc, ["Triệu chứng", "Nguyên nhân khả dĩ", "Cách xử lý"], [
        ["Missing Mapillary config/directory", "Sai dataset-root hoặc giải nén sai tầng", "Đối chiếu cấu trúc mục 4.1; dry run trước."],
        ["Cannot hardlink", "Source/output khác volume hoặc filesystem không hỗ trợ", "Dùng --image-mode copy; cân dung lượng."],
        ["Output is not empty", "Thư mục đích có dữ liệu", "Tạo output mới. Chỉ dùng --allow-existing sau đối soát stale file."],
        ["Model classes incompatible", "Tên/thứ tự class checkpoint sai", "Đọc danh sách class từ YOLO; sửa cấu hình train hoặc chọn đúng weight."],
        ["CUDA out of memory", "Batch/crop dày, imgsz lớn", "Pipeline tự giảm crop batch; với object/train giảm batch, tắt save-video/crops nếu cần."],
        ["Không thấy person/bicycle", "Luồng nghiệp vụ chủ động lọc chỉ vehicle class", "Đây là hành vi hiện tại; thay đổi logic lọc nếu nghiệp vụ cần."],
        ["Video thiếu audio", "Renderer chỉ ghi frame video", "Mux audio bằng bước hậu xử lý riêng nếu yêu cầu."],
        ["Engine bị từ chối", "Thiếu/sai manifest hoặc khác source/build host", "Rebuild và --validate trên máy đích."],
        ["Pipeline busy", "Worker/CLI khác giữ .pipeline.lock", "Không chạy hai inference lane cùng GPU; dừng đúng process giữ lock."],
        ["Mục lục chưa có số trang", "Word chưa update field", "Ctrl+A, F9 và cập nhật toàn bộ bảng."],
    ])

    add_heading(doc, "13. Rủi ro kỹ thuật và khuyến nghị", 1)
    add_table(doc, ["Mức", "Vấn đề", "Khuyến nghị"], [
        ["Cao", "Credential API hard-code; local API không auth", "Di chuyển sang secret store/env; rotate; firewall/VPN; thêm API key hoặc mTLS."],
        ["Cao", "no-group nhưng mô tả/manifest nói có group", "Sửa mô tả và ghi chú manifest; thêm test xác nhận mapping không có person-group."],
        ["Cao", "--allow-existing không dọn stale file", "Ưu tiên immutable output; thêm inventory/hash và fail khi có stem dư."],
        ["Trung bình", "Train sáu class nhưng production chỉ dùng bốn", "Xác nhận mục tiêu; nếu chỉ xe, cân nhắc train 4 class hoặc cho phép output person/bicycle."],
        ["Trung bình", "Class imbalance và domain shift Mapillary→Việt Nam", "Per-class/domain validation; hard-negative mining; fine-tune dữ liệu Việt Nam."],
        ["Trung bình", "Giai đoạn train thứ hai là resume, provenance ban đầu chưa đóng gói", "Lưu model card, tham số, code/data hash và parent checkpoint trong registry."],
        ["Thấp", "Tài liệu và entrypoint vận hành chưa đồng nhất", "Chuẩn hóa một entrypoint duy nhất cho triển khai."],
        ["Thấp", "Hai pass giữ frame metadata/observation trong RAM", "Với video dài, cân nhắc streaming sidecar/temporary index thay vì giữ toàn bộ."],
    ])

    add_heading(doc, "14. Runbook triển khai rút gọn", 1)
    add_numbered(doc, [
        "Xác nhận dataset source và license; dry run converter.",
        "Convert vào output mới; validate inventory/labels; khóa manifest/data version.",
        "Train vào run directory mới; lưu args/results/checkpoint; val per-class và test video Việt Nam.",
        "Đưa checkpoint tốt nhất vào kho model theo tên versioned; ghi SHA-256 và class names.",
        "Cập nhật cấu hình; chạy dry run của worker và bộ test tự động.",
        "Smoke ảnh, video PT; kiểm tra JSON/crops/video/performance.",
        "Nếu dùng TensorRT: export trên host đích, validate manifest, regression test PT↔engine.",
        "Cấu hình secret/firewall/lock; chạy one-shot một video; sau đó mới bật watch/serve.",
        "Theo dõi job failed, FPS, OOM, unknown rate, plate recall và drift theo camera/thời gian.",
    ])

    add_heading(doc, "Phụ lục A — Nhóm nguồn đã đối chiếu", 1)
    add_table(doc, ["Nhóm nguồn", "Thông tin sử dụng"], [
        ["Logic chuyển đổi dữ liệu", "Mapping, validation, conversion, CLI safety và manifest."],
        ["Dataset đã chuyển đổi", "Cấu hình dữ liệu, class list, thống kê conversion và inventory."],
        ["Artifact huấn luyện", "Tham số experiment, metric, checkpoint và provenance."],
        ["Logic suy luận", "Model contract, tracking, OCR, aggregation, video và output schema."],
        ["Cấu hình runtime", "Thiết lập PT/TensorRT, batching, threshold và tracker."],
        ["Logic dịch vụ", "Worker, endpoint, job store, publish workflow và security gap."],
        ["Công cụ TensorRT", "Export spec, manifest và validation."],
        ["Các biến thể thử nghiệm", "So sánh class-set, checkpoint và hành vi dùng chung."],
    ])

    add_heading(doc, "Phụ lục B — Giá trị kiểm chứng nhanh", 1)
    add_table(doc, ["Hạng mục", "Giá trị"], [
        ["Dataset production", "Mapillary v2/no-group: 18.000 train, 2.000 val, 5.000 test"],
        ["Data source", "Mapillary Vistas v2.0 polygon annotations"],
        ["Object checkpoint", "YOLO26l, detect, sáu lớp"],
        ["Object class order", "0 person, 1 bicycle, 2 bus, 3 car, 4 motorcycle, 5 truck"],
        ["Plate class", "0 License_Plate"],
        ["Character classes", "0123456789ABCDEFGHKLMNPRSTUVXYZ (31)"],
        ["Production object hash", "254c62efdb496e8415b28abe64dc3b67f51134d7cef167b91657faddf4377853"],
        ["Production parent run", "Giai đoạn train thứ hai ở 1280 px; best epoch 16"],
        ["Production runtime", "GPU, FP16, prefetch=8, microbatch=4, crop batch=8"],
        ["TensorRT runtime", "Engine dynamic FP16 kèm manifest tương thích host"],
    ])

    # Ask Word to update fields when opening.
    settings = doc.settings._element
    update_fields = OxmlElement("w:updateFields")
    update_fields.set(qn("w:val"), "true")
    settings.append(update_fields)

    DOCS.mkdir(parents=True, exist_ok=True)
    doc.save(OUTPUT)
    with ZipFile(OUTPUT) as archive:
        if archive.testzip() is not None:
            raise RuntimeError("DOCX ZIP validation failed")
    reopened = Document(OUTPUT)
    if len(reopened.tables) < 40 or len(reopened.inline_shapes) != 2:
        raise RuntimeError("DOCX content validation failed")
    print(
        f"VALID: {OUTPUT} | {OUTPUT.stat().st_size} bytes | "
        f"{len(reopened.paragraphs)} paragraphs | {len(reopened.tables)} tables | "
        f"{len(reopened.inline_shapes)} figures"
    )


if __name__ == "__main__":
    build_document()
