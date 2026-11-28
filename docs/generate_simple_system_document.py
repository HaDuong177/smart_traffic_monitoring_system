from __future__ import annotations

from pathlib import Path
from zipfile import ZipFile

import matplotlib.pyplot as plt
from matplotlib.patches import Rectangle
from docx import Document
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor


OUTPUT = Path(__file__).parent / "TAI_LIEU_HE_THONG_NHAN_DIEN_BIEN_SO_DON_GIAN.docx"
DIAGRAM = Path(__file__).parent / "_generated_assets" / "pipeline_3_tang_doc.png"
INFERENCE_DIAGRAM = Path(__file__).parent / "_generated_assets" / "quy_trinh_inference_chi_tiet.png"
BLUE = "1F4E78"
LIGHT_BLUE = "DCE6F1"
LIGHT_GRAY = "F3F5F7"
WHITE = "FFFFFF"


def shade(cell, color: str) -> None:
    props = cell._tc.get_or_add_tcPr()
    node = props.find(qn("w:shd"))
    if node is None:
        node = OxmlElement("w:shd")
        props.append(node)
    node.set(qn("w:fill"), color)


def set_cell_margins(cell, value: int = 100) -> None:
    props = cell._tc.get_or_add_tcPr()
    margins = props.first_child_found_in("w:tcMar")
    if margins is None:
        margins = OxmlElement("w:tcMar")
        props.append(margins)
    for side in ("top", "start", "bottom", "end"):
        node = OxmlElement(f"w:{side}")
        node.set(qn("w:w"), str(value))
        node.set(qn("w:type"), "dxa")
        margins.append(node)


def add_table(doc: Document, headers: list[str], rows: list[list[str]], widths=None):
    table = doc.add_table(rows=1, cols=len(headers))
    table.style = "Table Grid"
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    for index, header in enumerate(headers):
        cell = table.rows[0].cells[index]
        shade(cell, BLUE)
        cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
        run = cell.paragraphs[0].add_run(header)
        run.bold = True
        run.font.color.rgb = RGBColor.from_string(WHITE)
    for row_index, values in enumerate(rows):
        cells = table.add_row().cells
        for column, value in enumerate(values):
            cells[column].text = str(value)
            cells[column].vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
            set_cell_margins(cells[column])
            if row_index % 2:
                shade(cells[column], LIGHT_GRAY)
    if widths:
        for row in table.rows:
            for index, width in enumerate(widths):
                row.cells[index].width = Cm(width)
    doc.add_paragraph()
    return table


def add_code(doc: Document, code: str) -> None:
    # Các lệnh nhiều dòng được trình bày theo cú pháp PowerShell trên Windows.
    code = code.replace(f" {chr(92)}\n", " `\n")
    paragraph = doc.add_paragraph(style="Code Block")
    paragraph.paragraph_format.keep_together = True
    paragraph.add_run(code.strip())
    props = paragraph._p.get_or_add_pPr()
    fill = OxmlElement("w:shd")
    fill.set(qn("w:fill"), "F7F7F7")
    props.append(fill)
    borders = OxmlElement("w:pBdr")
    left = OxmlElement("w:left")
    left.set(qn("w:val"), "single")
    left.set(qn("w:sz"), "10")
    left.set(qn("w:space"), "6")
    left.set(qn("w:color"), BLUE)
    borders.append(left)
    props.append(borders)


def add_bullets(doc: Document, items: list[str]) -> None:
    for item in items:
        doc.add_paragraph(item, style="List Bullet")


def add_key_paragraph(doc: Document, label: str, text: str) -> None:
    paragraph = doc.add_paragraph()
    paragraph.add_run(label + ": ").bold = True
    paragraph.add_run(text)


def add_hyperlink(paragraph, text: str, url: str) -> None:
    relationship = paragraph.part.relate_to(
        url,
        "http://schemas.openxmlformats.org/officeDocument/2006/relationships/hyperlink",
        is_external=True,
    )
    hyperlink = OxmlElement("w:hyperlink")
    hyperlink.set(qn("r:id"), relationship)
    run = OxmlElement("w:r")
    props = OxmlElement("w:rPr")
    color = OxmlElement("w:color")
    color.set(qn("w:val"), "0563C1")
    underline = OxmlElement("w:u")
    underline.set(qn("w:val"), "single")
    props.extend([color, underline])
    text_node = OxmlElement("w:t")
    text_node.text = text
    run.extend([props, text_node])
    hyperlink.append(run)
    paragraph._p.append(hyperlink)


def create_pipeline_diagram() -> None:
    DIAGRAM.parent.mkdir(parents=True, exist_ok=True)
    fig, ax = plt.subplots(figsize=(4.2, 7.2), dpi=180)
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1)
    ax.axis("off")

    blocks = [
        (0.82, "ẢNH / VIDEO"),
        (0.60, "PHÁT HIỆN PHƯƠNG TIỆN"),
        (0.38, "PHÁT HIỆN BIỂN SỐ"),
        (0.16, "PHÁT HIỆN KÝ TỰ\nVÀ GHÉP BIỂN SỐ"),
    ]
    left, width, height = 0.15, 0.70, 0.12
    for index, (center_y, label) in enumerate(blocks):
        bottom = center_y - height / 2
        ax.add_patch(Rectangle(
            (left, bottom), width, height,
            facecolor="#DCE6F1", edgecolor="#1F4E78", linewidth=1.8,
        ))
        ax.text(
            0.5, center_y, label,
            ha="center", va="center", fontsize=11, fontfamily="DejaVu Sans",
            fontweight="bold", color="#17365D", linespacing=1.35,
        )
        if index < len(blocks) - 1:
            next_center = blocks[index + 1][0]
            ax.annotate(
                "",
                xy=(0.5, next_center + height / 2 + 0.012),
                xytext=(0.5, center_y - height / 2 - 0.012),
                arrowprops={"arrowstyle": "-|>", "color": "#1F4E78", "lw": 1.8},
            )

    fig.savefig(DIAGRAM, bbox_inches="tight", pad_inches=0.08, facecolor="white")
    plt.close(fig)


def add_pipeline_diagram(doc: Document) -> None:
    create_pipeline_diagram()
    paragraph = doc.add_paragraph()
    paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
    paragraph.add_run().add_picture(str(DIAGRAM), width=Cm(8.2))


def create_inference_diagram() -> None:
    INFERENCE_DIAGRAM.parent.mkdir(parents=True, exist_ok=True)
    fig, ax = plt.subplots(figsize=(5.2, 10.0), dpi=180)
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1)
    ax.axis("off")

    blocks = [
        (0.93, "ẢNH / FRAME VIDEO"),
        (0.81, "MÔ HÌNH 1: OBJECT\nbbox xe + class + confidence + track ID"),
        (0.69, "CROP PHƯƠNG TIỆN\nmở rộng thêm 10%"),
        (0.57, "MÔ HÌNH 2: LICENSE PLATE\nbbox biển số + confidence"),
        (0.45, "CROP BIỂN SỐ\nmở rộng thêm 10%"),
        (0.33, "MÔ HÌNH 3: CHARACTER\nbbox + class + confidence\ncủa từng ký tự"),
        (0.21, "GHÉP VÀ LỌC\nxếp dòng, chuẩn hóa\nkiểm tra định dạng Việt Nam"),
        (0.09, "VOTING THEO TRACK\nchọn chuỗi ổn định → kết quả cuối"),
    ]
    left, width, height = 0.09, 0.82, 0.085
    for index, (center_y, label) in enumerate(blocks):
        ax.add_patch(Rectangle(
            (left, center_y - height / 2), width, height,
            facecolor="#DCE6F1", edgecolor="#1F4E78", linewidth=1.8,
        ))
        ax.text(
            0.5, center_y, label,
            ha="center", va="center", fontsize=9.5, fontfamily="DejaVu Sans",
            fontweight="bold", color="#17365D", linespacing=1.3,
        )
        if index < len(blocks) - 1:
            next_y = blocks[index + 1][0]
            ax.annotate(
                "",
                xy=(0.5, next_y + height / 2 + 0.006),
                xytext=(0.5, center_y - height / 2 - 0.006),
                arrowprops={"arrowstyle": "-|>", "color": "#1F4E78", "lw": 1.7},
            )

    fig.savefig(INFERENCE_DIAGRAM, bbox_inches="tight", pad_inches=0.06, facecolor="white")
    plt.close(fig)


def add_inference_diagram(doc: Document) -> None:
    create_inference_diagram()
    paragraph = doc.add_paragraph()
    paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
    paragraph.add_run().add_picture(str(INFERENCE_DIAGRAM), width=Cm(10.5))


def configure_document(doc: Document) -> None:
    section = doc.sections[0]
    section.top_margin = Cm(1.8)
    section.bottom_margin = Cm(1.8)
    section.left_margin = Cm(2.2)
    section.right_margin = Cm(2.0)

    normal = doc.styles["Normal"]
    normal.font.name = "Aptos"
    normal._element.rPr.rFonts.set(qn("w:eastAsia"), "Aptos")
    normal.font.size = Pt(13)
    normal.paragraph_format.space_after = Pt(6)
    normal.paragraph_format.line_spacing = 1.15

    for name, size in (("Heading 1", 19), ("Heading 2", 15)):
        style = doc.styles[name]
        style.font.name = "Aptos Display"
        style._element.rPr.rFonts.set(qn("w:eastAsia"), "Aptos Display")
        style.font.size = Pt(size)
        style.font.bold = True
        style.font.color.rgb = RGBColor.from_string(BLUE)
        style.paragraph_format.keep_with_next = True
        style.paragraph_format.space_before = Pt(10)
        style.paragraph_format.space_after = Pt(5)

    if "Code Block" not in doc.styles:
        style = doc.styles.add_style("Code Block", 1)
    else:
        style = doc.styles["Code Block"]
    style.font.name = "Cascadia Mono"
    style._element.rPr.rFonts.set(qn("w:eastAsia"), "Cascadia Mono")
    style.font.size = Pt(11)
    style.paragraph_format.left_indent = Cm(0.3)
    style.paragraph_format.space_before = Pt(3)
    style.paragraph_format.space_after = Pt(7)


def build_document() -> None:
    doc = Document()
    configure_document(doc)
    doc.core_properties.title = "Hệ thống nhận diện biển số bằng ba mô hình YOLO"
    doc.core_properties.subject = "Mô hình, dữ liệu, huấn luyện và inference GPU"

    doc.add_heading("1. Giới thiệu tổng quát hệ thống", level=1)
    paragraph = doc.add_paragraph()
    paragraph.add_run("Hệ thống nhận diện được xây dựng theo kiến trúc ").bold = False
    paragraph.add_run("phân tầng gồm ba detector liên tiếp").bold = True
    paragraph.add_run(", trong đó đầu ra của tầng trước được sử dụng làm vùng đầu vào cho tầng sau. ")
    paragraph.add_run("Tầng 1 – Object Detector").bold = True
    paragraph.add_run(" thực hiện phát hiện các đối tượng trên toàn bộ ảnh hoặc frame video. Trong pipeline nghiệp vụ, các phương tiện gồm ")
    run = paragraph.add_run("car, motorcycle, bus và truck")
    run.italic = True
    paragraph.add_run(" được giữ lại để tiếp tục xử lý. ")
    paragraph.add_run("Tầng 2 – License Plate Detector").bold = True
    paragraph.add_run(" nhận vùng ảnh phương tiện đã được crop từ tầng 1 và xác định vị trí ")
    paragraph.add_run("biển số").bold = True
    paragraph.add_run(" bên trong phương tiện. Sau đó, vùng biển số được crop và chuyển tới ")
    paragraph.add_run("Tầng 3 – Character Detector").bold = True
    paragraph.add_run(", có nhiệm vụ phát hiện và phân loại từng ký tự thuộc bộ ")
    paragraph.add_run("31 lớp ký tự").bold = True
    paragraph.add_run(". Các ký tự được sắp xếp theo vị trí, ghép thành chuỗi và kiểm tra theo dạng biển số Việt Nam.")
    add_pipeline_diagram(doc)

    doc.add_heading("2. Mô hình Object Detector", level=1)
    doc.add_heading("2.1 Mô hình sử dụng", level=2)
    doc.add_paragraph(
        "Tầng đầu tiên dùng YOLO26l cho bài toán object detection. Model nhận toàn bộ ảnh hoặc frame video và trả về tên lớp, độ tin cậy và bounding box của từng đối tượng. Dataset có sáu lớp gồm person, bicycle, bus, car, motorcycle và truck. Khi chạy nghiệp vụ biển số, person và bicycle được bỏ qua."
    )

    doc.add_heading("2.2 Dữ liệu Mapillary sáu lớp", level=2)
    doc.add_paragraph(
        "Dữ liệu gốc lấy từ Mapillary Vistas. Annotation của Mapillary mô tả đối tượng bằng polygon. Polygon là một đa giác gồm nhiều điểm nối tiếp nhau bao quanh hình dạng thật của đối tượng. Cách gán nhãn này chi tiết hơn hình chữ nhật vì có thể bám sát đường viền của người hoặc phương tiện."
    )
    doc.add_paragraph(
        "Sau khi chuyển đổi, dữ liệu có sáu lớp theo thứ tự: 0 – person, 1 – bicycle, 2 – bus, 3 – car, 4 – motorcycle và 5 – truck. Người điều khiển xe đạp hoặc xe máy được gom vào lớp person; phương tiện chỉ được ghi riêng khi annotation nguồn có nhãn phương tiện tương ứng."
    )

    doc.add_heading("2.3 Chuyển polygon sang bounding box", level=2)
    doc.add_paragraph(
        "YOLO detection không học trực tiếp từ polygon. Vì vậy, với mỗi polygon, hệ thống lấy tọa độ nhỏ nhất và lớn nhất theo hai trục để tạo một hình chữ nhật bao toàn bộ đối tượng. Hình chữ nhật này được giới hạn trong kích thước ảnh và các box quá nhỏ hoặc không hợp lệ sẽ bị loại."
    )
    add_code(doc, """
x_min = min(x của các điểm)       x_max = max(x của các điểm)
y_min = min(y của các điểm)       y_max = max(y của các điểm)

x_center = (x_min + x_max) / 2
y_center = (y_min + y_max) / 2
width    = x_max - x_min
height   = y_max - y_min
""")

    doc.add_heading("2.4 Định dạng nhãn YOLO", level=2)
    doc.add_paragraph(
        "Mỗi đối tượng được ghi trên một dòng theo thứ tự: class_id, x_center, y_center, width và height. Bốn tọa độ được chia cho chiều rộng hoặc chiều cao ảnh để đưa về khoảng từ 0 đến 1. x_center và y_center là tâm của box; width và height là kích thước box."
    )
    add_code(doc, "<class_id> <x_center> <y_center> <width> <height>\n3 0.156250 0.370370 0.208330 0.370370")

    doc.add_heading("2.5 Tham số huấn luyện", level=2)
    add_bullets(doc, [
        "Model: YOLO26l pretrained, task detect.",
        "epochs=40, imgsz=1280, batch=2.",
        "device=0, workers=4, amp=True.",
        "seed=42, deterministic=True để các lần train ít sai khác.",
        "optimizer=auto, lr0=0.01, lrf=0.01.",
        "cls_pw=0.25; tham số này giảm ảnh hưởng của classification loss.",
        "Tắt HSV, biến đổi hình học, flip, mosaic và mixup để bám đúng cấu hình production đã dùng.",
    ])
    doc.add_paragraph("Lệnh CLI tương ứng:")
    add_code(doc, """
yolo detect train model=yolo26l.pt data=<mapillary-config> \\
  epochs=40 imgsz=1280 batch=2 device=0 workers=4 amp=True \\
  seed=42 deterministic=True optimizer=auto lr0=0.01 lrf=0.01 cls_pw=0.25 \\
  hsv_h=0 hsv_s=0 hsv_v=0 degrees=0 translate=0 scale=0 shear=0 \\
  perspective=0 flipud=0 fliplr=0 mosaic=0 mixup=0 close_mosaic=0
""")

    doc.add_heading("3. Mô hình License Plate Detector", level=1)
    doc.add_paragraph(
        "Tầng thứ hai dùng YOLO11l đã được fine-tune để phát hiện biển số. Model nhận crop của từng phương tiện và trả về bounding box của biển số. Model chỉ có một lớp là License_Plate. Việc dùng crop phương tiện giúp giảm vùng tìm kiếm và hạn chế các vật thể không liên quan trong ảnh."
    )
    paragraph = doc.add_paragraph("Model được lấy từ Hugging Face: ")
    add_hyperlink(
        paragraph,
        "morsetechlab/yolov11-license-plate-detection",
        "https://huggingface.co/morsetechlab/yolov11-license-plate-detection",
    )
    doc.add_paragraph(
        "Theo trang model, YOLO11l được train với ảnh 640 × 640 trong 300 epoch, batch 16 và patience 15. Dataset nguồn có 10.125 ảnh ở định dạng YOLO. Trang model cũng cảnh báo dữ liệu nguồn có ảnh gần trùng giữa các split, vì vậy metric công bố có thể cao hơn khả năng thực tế. Model cần được kiểm tra lại trên ảnh và video giao thông Việt Nam trước khi đưa vào production."
    )
    doc.add_paragraph(
        "Khi inference, model dùng imgsz=640, conf=0.25 và iou=0.50. Crop xe và crop biển được mở rộng thêm 10% để hạn chế mất mép. Vùng biển nhỏ hơn 24 × 8 pixel được bỏ qua vì thường không đủ chi tiết để đọc ký tự."
    )

    doc.add_heading("4. Mô hình đọc biển số", level=1)
    doc.add_heading("4.1 Mô hình và dữ liệu", level=2)
    doc.add_paragraph(
        "Tầng thứ ba dùng YOLO11l cho bài toán phát hiện ký tự. Đầu vào là ảnh crop biển số; đầu ra là bounding box và lớp của từng ký tự. Dữ liệu gồm 3.658 ảnh biển số và 30.976 bounding box ký tự, được chia thành train, validation và test. Nhãn đã ở định dạng YOLO detection."
    )
    doc.add_paragraph(
        "Model có 31 lớp theo đúng thứ tự: 0–9 và A, B, C, D, E, F, G, H, K, L, M, N, P, R, S, T, U, V, X, Y, Z. Các chữ I, J, O, Q và W không nằm trong bộ lớp hiện tại. Thứ tự lớp phải được giữ nguyên giữa dữ liệu train và model inference."
    )
    doc.add_heading("4.2 Tham số huấn luyện", level=2)
    add_bullets(doc, [
        "Model: YOLO11l pretrained, task detect.",
        "epochs=100, imgsz=640, batch=10.",
        "device=0, workers=8, cache=disk, amp=True.",
        "seed=0, deterministic=True để các lần train ít sai khác.",
        "optimizer=auto, lr0=0.01, lrf=0.01.",
        "Augmentation chính: HSV, translate=0.1, scale=0.5, fliplr=0.5 và mosaic=1.0.",
        "close_mosaic=10 để tắt mosaic trong 10 epoch cuối và giúp model ổn định trước khi kết thúc.",
    ])
    doc.add_paragraph("Lệnh CLI tương ứng:")
    add_code(doc, """
yolo detect train model=yolo11l.pt data=<character-config> \\
  epochs=100 imgsz=640 batch=10 device=0 workers=8 \\
  cache=disk amp=True seed=0 deterministic=True optimizer=auto \\
  lr0=0.01 lrf=0.01 hsv_h=0.015 hsv_s=0.7 hsv_v=0.4 \\
  degrees=0 translate=0.1 scale=0.5 shear=0 perspective=0 \\
  flipud=0 fliplr=0.5 mosaic=1.0 mixup=0 close_mosaic=10
""")
    doc.add_heading("4.3 Ghép các ký tự thành biển số", level=2)
    add_bullets(doc, [
        "Loại các ký tự có độ tin cậy thấp hoặc bounding box chồng lên nhau quá nhiều.",
        "Dựa vào vị trí theo chiều dọc để xác định biển một dòng hay hai dòng.",
        "Sắp xếp ký tự từ trái sang phải trong từng dòng.",
        "Ghép ký tự, chuẩn hóa chuỗi và kiểm tra dạng biển số Việt Nam.",
        "Với video, gom nhiều kết quả của cùng một xe và chọn chuỗi ổn định nhất.",
    ])

    doc.add_heading("5. Code inference và tối ưu GPU", level=1)
    doc.add_heading("5.1 Các module và chức năng", level=2)
    add_bullets(doc, [
        "Cấu hình: đọc đường dẫn model, GPU, threshold và batch; kiểm tra các giá trị trước khi chạy.",
        "Quản lý model: nạp ba model một lần, kiểm tra đúng số lớp và thực hiện dự đoán.",
        "Video: đọc trước frame, lấy FPS/kích thước và ghi video kết quả khi cần.",
        "Tracking: giữ cùng một ID cho một xe qua nhiều frame.",
        "Đọc biển số: crop xe, tìm biển, phát hiện ký tự, sắp xếp và ghép chuỗi.",
        "Tổng hợp: gom nhiều lần đọc của cùng một xe và chọn kết quả ổn định nhất.",
        "Pipeline chính: điều phối toàn bộ các bước và ghi kết quả cuối.",
    ])

    doc.add_heading("5.2 Luồng inference video", level=2)
    add_inference_diagram(doc)
    add_key_paragraph(
        doc,
        "Bước 1 – Đọc video",
        "video được đọc thành từng frame. Một luồng riêng đọc trước tối đa 8 frame để GPU không phải chờ dữ liệu.",
    )
    add_key_paragraph(
        doc,
        "Bước 2 – Object Detector",
        "model thứ nhất chạy trên toàn bộ frame. Output của mỗi phương tiện gồm bounding box, tên lớp và confidence. Với video, tracker gắn thêm track ID để nhận ra cùng một xe ở các frame khác nhau. Chỉ car, motorcycle, bus và truck đi tiếp.",
    )
    add_key_paragraph(
        doc,
        "Bước 3 – Crop phương tiện",
        "bounding box của xe được mở rộng thêm 10%, giới hạn trong khung ảnh rồi crop. Output của bước này là các ảnh nhỏ, mỗi ảnh chỉ chứa một phương tiện và vẫn giữ track ID của xe.",
    )
    add_key_paragraph(
        doc,
        "Bước 4 – License Plate Detector",
        "model thứ hai chạy trên batch ảnh crop phương tiện. Output gồm bounding box và confidence của biển số. Tọa độ box ban đầu nằm trong crop xe, sau đó được đổi về tọa độ của frame gốc. Các box trùng được loại và mỗi track chỉ giữ ứng viên tốt nhất trong frame.",
    )
    add_key_paragraph(
        doc,
        "Bước 5 – Crop biển số",
        "box biển số được mở rộng thêm 10% rồi crop từ frame gốc. Crop nhỏ hơn 24 × 8 pixel hoặc nằm ngoài ảnh bị bỏ. Output là batch ảnh biển số dùng cho model ký tự.",
    )
    add_key_paragraph(
        doc,
        "Bước 6 – Character Detector",
        "model thứ ba trả về bounding box, lớp và confidence của từng ký tự. Các ký tự chồng lấn được lọc, sau đó được chia thành một hoặc hai dòng và sắp xếp từ trái sang phải.",
    )
    add_key_paragraph(
        doc,
        "Bước 7 – Chuẩn hóa và kiểm tra",
        "chuỗi được chuyển thành chữ hoa và bỏ khoảng trắng hoặc dấu phân cách. Hệ thống không tự đổi ký tự dễ nhầm như O thành 0 hay I thành 1.",
    )
    add_key_paragraph(
        doc,
        "Bước 8 – Voting theo track",
        "các kết quả đọc của cùng một track được gom theo chuỗi giống nhau. Chuỗi hợp lệ theo định dạng Việt Nam được ưu tiên, sau đó hệ thống cộng confidence qua các frame để chọn chuỗi ổn định nhất.",
    )
    add_key_paragraph(
        doc,
        "Kết quả cuối",
        "mỗi xe có track ID, loại phương tiện, biển số hoặc trạng thái unknown, confidence, thời gian xuất hiện và frame tốt nhất để lấy thumbnail. Nếu cần video chú thích, hệ thống đọc video lần thứ hai và vẽ kết quả đã chốt lên từng frame.",
    )

    doc.add_heading("5.2.1 Cách lọc định dạng biển số Việt Nam", level=2)
    add_bullets(doc, [
        "Ô tô, xe buýt và xe tải: 2 chữ số tỉnh + 1 hoặc 2 chữ cái + 4 đến 6 chữ số. Ví dụ: 30A12345.",
        "Xe máy: 2 chữ số tỉnh + 1 chữ cái + 1 chữ cái hoặc chữ số + 4 đến 6 chữ số. Ví dụ: 59X112345.",
        "Nếu chưa biết loại xe, hệ thống dùng mẫu chung: 2 chữ số + 1 chữ cái + tối đa 1 chữ cái hoặc chữ số + 4 đến 6 chữ số.",
        "Chuỗi sai mẫu vẫn có thể được giữ làm thông tin tham khảo, nhưng kết quả cuối được đánh dấu unknown.",
    ])

    doc.add_heading("5.2.2 Cách voting chọn biển số", level=2)
    add_bullets(doc, [
        "Mỗi track chỉ giữ tối đa một kết quả OCR trong một frame để một frame không được tính nhiều lần.",
        "Các kết quả có cùng chuỗi sau chuẩn hóa được gom thành một nhóm.",
        "Nếu có ít nhất một nhóm đúng định dạng Việt Nam, các nhóm sai định dạng không tham gia chọn kết quả cuối.",
        "Điểm vote của một chuỗi là tổng confidence ký tự trung bình của chuỗi đó qua các frame.",
        "Nếu hai chuỗi có cùng điểm, lần lượt so confidence trung bình, số frame xuất hiện và confidence cao nhất.",
        "Confidence cuối là trung bình confidence của các frame thuộc chuỗi thắng.",
        "Kết quả chỉ được chấp nhận khi đúng định dạng và confidence cuối từ 0.35 trở lên; nếu không sẽ trả unknown.",
        "Loại phương tiện cũng được vote bằng cách cộng confidence của lớp qua các frame của cùng track.",
    ])
    doc.add_paragraph("Đoạn giả mã dưới đây thể hiện phần logic quan trọng nhất:")
    add_code(doc, """
models = load_models_once()

for frames in read_video_by_batch():
    vehicles = detect_and_track(frames)
    plates = detect_plates(crop_vehicles(frames, vehicles))
    characters = detect_characters(crop_plates(plates))
    save_observations(vehicles, plates, characters)

results = select_best_plate_for_each_vehicle()
save_results(results)
""")

    doc.add_heading("5.3 Cách tối ưu cho GPU", level=2)
    add_bullets(doc, [
        "Ba model được nạp một lần và giữ trong VRAM để dùng lại cho nhiều frame hoặc video.",
        "Inference dùng FP16 để giảm bộ nhớ và tăng tốc trên GPU.",
        "Đọc trước 8 frame để GPU ít phải chờ thao tác đọc video.",
        "Gom 4 frame thành một microbatch; crop biển và ký tự được xử lý theo batch 8.",
        "Nếu thiếu VRAM, batch được giảm một nửa rồi chạy lại thay vì dừng toàn bộ job.",
        "Video kết quả chỉ được render khi cần vì bước này tốn thêm CPU và thời gian ghi file.",
        "Mỗi GPU chỉ chạy một luồng inference để tránh tranh VRAM.",
        "Có thể dùng TensorRT FP16 để tăng tốc thêm, nhưng phải kiểm tra lại độ chính xác sau khi chuyển đổi.",
    ])

    doc.add_heading("5.4 FP16 và chuyển model sang TensorRT", level=2)
    doc.add_paragraph(
        "FP16 là cách lưu và tính toán số thực bằng 16 bit thay vì 32 bit. Mỗi giá trị chiếm ít bộ nhớ hơn nên giảm lượng dữ liệu phải truyền trong GPU. Các GPU NVIDIA hiện đại cũng có phần cứng chuyên xử lý FP16, vì vậy inference thường nhanh hơn và dùng ít VRAM hơn. Đổi lại, kết quả confidence có thể lệch nhẹ so với FP32."
    )
    doc.add_paragraph(
        "Checkpoint PyTorch có tính linh hoạt cao nhưng vẫn phải đi qua runtime PyTorch khi inference. Khi export sang TensorRT, mạng được biên dịch thành engine dành cho GPU đích. TensorRT có thể gộp các phép toán, chọn kernel phù hợp và tối ưu cách dùng bộ nhớ. Việc chuyển đổi hữu ích khi cần giảm độ trễ, tăng FPS hoặc xử lý nhiều crop biển số và ký tự hơn trong cùng thời gian. Pipeline vẫn có thể chạy checkpoint PyTorch; chỉ cần convert khi muốn dùng TensorRT."
    )
    doc.add_paragraph("Ví dụ chuyển Object Detector sang TensorRT FP16:")
    add_code(doc, """
from ultralytics import YOLO

model = YOLO("../weights/object__yolo26l__mapillary6_1280p.pt")

model.export(
    format="engine",
    half=True,
    imgsz=1280,
    batch=1,
    device=0
)
""")
    add_bullets(doc, [
        "format=\"engine\": xuất model sang TensorRT engine.",
        "half=True: dùng FP16 trong engine.",
        "imgsz=1280: giữ đúng kích thước đầu vào của Object Detector.",
        "batch=1: mỗi lần engine Object Detector nhận một frame.",
        "device=0: build engine trên GPU đầu tiên.",
        "Đoạn code trên chỉ áp dụng cho Object Detector. Nếu convert model biển số và model ký tự, dùng imgsz=640, batch=8 và dynamic=True vì số crop ở batch cuối có thể nhỏ hơn 8.",
        "Engine phụ thuộc GPU, driver, CUDA và TensorRT; nên export trên chính máy sẽ chạy production.",
        "Sau khi convert cần so sánh lại bounding box, confidence và recall với checkpoint gốc trước khi sử dụng.",
    ])

    doc.add_heading("5.5 Các cờ CLI", level=2)
    doc.add_paragraph("Cú pháp chung:")
    add_code(doc, "python -m plate_pipeline [nguồn đầu vào] --output \"OUTPUT_DIR\" --config \"CONFIG_YAML\" [tùy chọn]")
    add_bullets(doc, [
        "--input \"VIDEO_OR_URL\": nhận một video local, URL HTTP hoặc luồng RTSP.",
        "--image \"IMAGE\": nhận một ảnh. Chỉ được dùng một trong hai cờ --input và --image.",
        "--output \"OUTPUT_DIR\": nơi lưu kết quả. Cờ này bắt buộc.",
        "--config \"CONFIG_YAML\": cấu hình model và tham số inference. Cờ này bắt buộc.",
        "--device 0: dùng GPU đầu tiên. Có thể đổi thành 1 cho GPU thứ hai hoặc cpu để chạy bằng CPU.",
        "--detect-plates-only: chỉ tìm phương tiện và biển số, không nạp model ký tự và không đọc nội dung biển.",
        "--save-crops: lưu các vùng ảnh phương tiện và biển số đã dùng cho model.",
        "--save-video: tạo video có bounding box và nhãn. Cờ này chỉ có tác dụng với đầu vào video.",
        "--help: hiển thị hướng dẫn và toàn bộ cờ hiện có.",
    ])

    doc.add_heading("5.6 CLI cho từng chức năng", level=2)
    doc.add_paragraph("Nhận diện đầy đủ trên một video:")
    add_code(doc, "python -m plate_pipeline --input \"VIDEO\" --output \"OUTPUT_DIR\" --config \"CONFIG_YAML\"")

    doc.add_paragraph("Nhận diện đầy đủ trên một ảnh:")
    add_code(doc, "python -m plate_pipeline --image \"IMAGE\" --output \"OUTPUT_DIR\" --config \"CONFIG_YAML\"")

    doc.add_paragraph("Đọc video từ HTTP hoặc RTSP:")
    add_code(doc, "python -m plate_pipeline --input \"VIDEO_URL\" --output \"OUTPUT_DIR\" --config \"CONFIG_YAML\"")

    doc.add_paragraph("Chỉ phát hiện vị trí biển số, không đọc ký tự:")
    add_code(doc, "python -m plate_pipeline --input \"VIDEO\" --output \"OUTPUT_DIR\" --config \"CONFIG_YAML\" --detect-plates-only")

    doc.add_paragraph("Lưu crop phương tiện và biển số:")
    add_code(doc, "python -m plate_pipeline --input \"VIDEO\" --output \"OUTPUT_DIR\" --config \"CONFIG_YAML\" --save-crops")

    doc.add_paragraph("Tạo video có bounding box và biển số:")
    add_code(doc, "python -m plate_pipeline --input \"VIDEO\" --output \"OUTPUT_DIR\" --config \"CONFIG_YAML\" --save-video")

    doc.add_paragraph("Chọn GPU và kết hợp nhiều chức năng:")
    add_code(doc, "python -m plate_pipeline --input \"VIDEO\" --output \"OUTPUT_DIR\" --config \"CONFIG_YAML\" --device 0 --save-crops --save-video")

    doc.add_paragraph("Chạy bằng CPU để kiểm tra nhanh khi không có CUDA:")
    add_code(doc, "python -m plate_pipeline --image \"IMAGE\" --output \"OUTPUT_DIR\" --config \"CONFIG_YAML\" --device cpu")

    doc.add_paragraph("Xem trợ giúp CLI:")
    add_code(doc, "python -m plate_pipeline --help")

    settings = doc.settings._element
    update_fields = OxmlElement("w:updateFields")
    update_fields.set(qn("w:val"), "true")
    settings.append(update_fields)

    doc.save(OUTPUT)
    with ZipFile(OUTPUT) as archive:
        if archive.testzip() is not None:
            raise RuntimeError("DOCX ZIP validation failed")
    reopened = Document(OUTPUT)
    if len(reopened.tables) != 0 or len(reopened.inline_shapes) != 2 or len(reopened.paragraphs) < 85:
        raise RuntimeError("DOCX content validation failed")
    print(
        f"VALID: {OUTPUT} | {OUTPUT.stat().st_size} bytes | "
        f"{len(reopened.paragraphs)} paragraphs | {len(reopened.tables)} tables"
    )


if __name__ == "__main__":
    build_document()
