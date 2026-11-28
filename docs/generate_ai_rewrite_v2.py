from __future__ import annotations

from pathlib import Path
import sys
from zipfile import ZipFile

from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.style import WD_STYLE_TYPE
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor


PROJECT = Path(__file__).resolve().parents[1]
DOCS = PROJECT / "docs"
ASSETS = DOCS / "_generated_assets" / "ai_rewrite_20260907"
OUTPUT = DOCS / "Tài liệu kỹ thuật - phần AI - viết lại.docx"


def configure_document(doc: Document) -> None:
    section = doc.sections[0]
    section.top_margin = Cm(2)
    section.bottom_margin = Cm(2)
    section.left_margin = Cm(2.5)
    section.right_margin = Cm(2)
    section.header_distance = Cm(0.5)
    section.footer_distance = Cm(0.7)
    section.header.paragraphs[0].text = ""

    styles = doc.styles
    normal = styles["Normal"]
    normal.font.name = "Times New Roman"
    normal._element.rPr.rFonts.set(qn("w:eastAsia"), "Times New Roman")
    normal.font.size = Pt(13)
    normal.font.color.rgb = RGBColor(0, 0, 0)
    normal.paragraph_format.line_spacing = 1.2
    normal.paragraph_format.space_after = Pt(6)
    normal.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY

    heading_settings = {
        "Title": (17, True),
        "Heading 1": (16, True),
        "Heading 2": (14, True),
        "Heading 3": (13, True),
    }
    for name, (size, bold) in heading_settings.items():
        style = styles[name]
        style.font.name = "Times New Roman"
        style._element.rPr.rFonts.set(qn("w:eastAsia"), "Times New Roman")
        style.font.size = Pt(size)
        style.font.bold = bold
        style.font.color.rgb = RGBColor(0, 0, 0)
        style.paragraph_format.keep_with_next = True
        style.paragraph_format.space_before = Pt(10)
        style.paragraph_format.space_after = Pt(5)

    for name in ("List Bullet", "List Bullet 2", "List Number", "List Number 2"):
        style = styles[name]
        style.font.name = "Times New Roman"
        style._element.rPr.rFonts.set(qn("w:eastAsia"), "Times New Roman")
        style.font.size = Pt(13)
        style.font.color.rgb = RGBColor(0, 0, 0)

    if "Code Sample" not in styles:
        code_style = styles.add_style("Code Sample", WD_STYLE_TYPE.PARAGRAPH)
    else:
        code_style = styles["Code Sample"]
    code_style.font.name = "Courier New"
    code_style._element.rPr.rFonts.set(qn("w:eastAsia"), "Courier New")
    code_style.font.size = Pt(10)
    code_style.font.color.rgb = RGBColor(0, 0, 0)
    code_style.paragraph_format.left_indent = Cm(0.5)
    code_style.paragraph_format.right_indent = Cm(0.3)
    code_style.paragraph_format.space_before = Pt(4)
    code_style.paragraph_format.space_after = Pt(8)
    code_style.paragraph_format.keep_together = True

    if "Caption" in styles:
        caption = styles["Caption"]
        caption.font.name = "Times New Roman"
        caption._element.rPr.rFonts.set(qn("w:eastAsia"), "Times New Roman")
        caption.font.size = Pt(11)
        caption.font.italic = True
        caption.font.color.rgb = RGBColor(0, 0, 0)

    footer = section.footer.paragraphs[0]
    footer.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = footer.add_run()
    begin = OxmlElement("w:fldChar")
    begin.set(qn("w:fldCharType"), "begin")
    instr = OxmlElement("w:instrText")
    instr.set(qn("xml:space"), "preserve")
    instr.text = " PAGE "
    separate = OxmlElement("w:fldChar")
    separate.set(qn("w:fldCharType"), "separate")
    end = OxmlElement("w:fldChar")
    end.set(qn("w:fldCharType"), "end")
    run._r.extend([begin, instr, separate, end])


def heading(doc: Document, text: str, level: int = 1) -> None:
    doc.add_heading(text, level=level)


def paragraph(doc: Document, text: str, *, lead: str | None = None) -> None:
    p = doc.add_paragraph()
    if lead and text.startswith(lead):
        p.add_run(lead).bold = True
        p.add_run(text[len(lead):])
    else:
        p.add_run(text)


def bullets(doc: Document, items: list[str], *, numbered: bool = False, level: int = 1) -> None:
    base = "List Number" if numbered else "List Bullet"
    style = base if level == 1 else f"{base} 2"
    for item in items:
        doc.add_paragraph(item, style=style)


def code(doc: Document, value: str) -> None:
    p = doc.add_paragraph(style="Code Sample")
    p.add_run(value.strip("\n"))
    p_pr = p._p.get_or_add_pPr()
    borders = OxmlElement("w:pBdr")
    left = OxmlElement("w:left")
    left.set(qn("w:val"), "single")
    left.set(qn("w:sz"), "8")
    left.set(qn("w:space"), "6")
    left.set(qn("w:color"), "000000")
    borders.append(left)
    p_pr.append(borders)


def add_caption(doc: Document, text: str) -> None:
    p = doc.add_paragraph(style="Caption")
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.add_run(text)


def add_picture(doc: Document, path: Path, caption: str, width_cm: float = 16.0) -> None:
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.keep_with_next = True
    p.add_run().add_picture(str(path), width=Cm(width_cm))
    add_caption(doc, caption)


def add_picture_pair(
    doc: Document,
    left_path: Path,
    left_caption: str,
    right_path: Path,
    right_caption: str,
    *,
    width_cm: float = 7.2,
) -> None:
    table = doc.add_table(rows=2, cols=2)
    table.style = "Table Grid"
    table.autofit = False
    for cell in table.rows[0].cells:
        cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
    for cell, path in zip(table.rows[0].cells, (left_path, right_path), strict=True):
        p = cell.paragraphs[0]
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.add_run().add_picture(str(path), width=Cm(width_cm))
    for cell, text in zip(table.rows[1].cells, (left_caption, right_caption), strict=True):
        p = cell.paragraphs[0]
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.style = doc.styles["Caption"]
        p.add_run(text)


def add_table(doc: Document, headers: list[str], rows: list[list[str]], widths: list[float] | None = None) -> None:
    table = doc.add_table(rows=1, cols=len(headers))
    table.style = "Table Grid"
    table.autofit = widths is None
    for index, text in enumerate(headers):
        cell = table.rows[0].cells[index]
        cell.text = text
        for run in cell.paragraphs[0].runs:
            run.bold = True
        if widths:
            cell.width = Cm(widths[index])
    for row in rows:
        cells = table.add_row().cells
        for index, text in enumerate(row):
            cells[index].text = text
            cells[index].vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
            if widths:
                cells[index].width = Cm(widths[index])


def page_break(doc: Document) -> None:
    doc.add_page_break()


def add_toc_field(doc: Document) -> None:
    p = doc.add_paragraph()
    run = p.add_run()
    begin = OxmlElement("w:fldChar")
    begin.set(qn("w:fldCharType"), "begin")
    instr = OxmlElement("w:instrText")
    instr.set(qn("xml:space"), "preserve")
    instr.text = ' TOC \\o "1-3" \\h \\z \\u '
    separate = OxmlElement("w:fldChar")
    separate.set(qn("w:fldCharType"), "separate")
    hint = OxmlElement("w:t")
    hint.text = "Mục lục được cập nhật khi mở tài liệu trong Microsoft Word."
    end = OxmlElement("w:fldChar")
    end.set(qn("w:fldCharType"), "end")
    run._r.extend([begin, instr, separate, hint, end])
    settings = doc.settings._element
    update = OxmlElement("w:updateFields")
    update.set(qn("w:val"), "true")
    settings.append(update)


def add_training_output_section(doc: Document) -> None:
    heading(doc, "Đầu ra sau huấn luyện và cách sử dụng", 3)
    code(doc, r'''
<THU_MUC_RUN>\
├── args.yaml
├── results.csv
├── results.png
├── BoxPR_curve.png
├── BoxP_curve.png
├── BoxR_curve.png
├── BoxF1_curve.png
├── confusion_matrix.png
├── confusion_matrix_normalized.png
├── labels.jpg
├── train_batch*.jpg
├── val_batch*_labels.jpg
├── val_batch*_pred.jpg
└── weights\
    ├── best.pt
    └── last.pt
''')
    add_table(
        doc,
        ["Tệp", "Nội dung và cách sử dụng"],
        [
            ["weights/best.pt", "Checkpoint đạt chỉ số validation tốt nhất; dùng cho inference, đánh giá test và chuyển sang ONNX/TensorRT."],
            ["weights/last.pt", "Checkpoint ở epoch cuối; dùng để tiếp tục train bằng resume=True, không mặc định thay best.pt trong production."],
            ["args.yaml", "Toàn bộ tham số của lần train; lưu cùng checkpoint để tái lập môi trường và so sánh các thử nghiệm."],
            ["results.csv", "Giá trị loss, precision, recall, mAP và learning rate theo từng epoch; dùng phân tích bằng bảng tính hoặc script."],
            ["results.png", "Biểu đồ tổng hợp loss train/val và metric theo epoch; dùng nhận biết hội tụ, overfit hoặc việc train dừng quá sớm."],
            ["BoxPR/P/R/F1_curve.png", "Quan hệ precision–recall và biến thiên theo confidence; dùng chọn ngưỡng confidence phù hợp với yêu cầu bỏ sót/báo nhầm."],
            ["confusion_matrix*.png", "Số lượng hoặc tỷ lệ nhầm giữa các lớp và background; dùng tìm lớp thiếu dữ liệu hoặc nhãn không nhất quán."],
            ["labels.jpg; train/val_batch*.jpg", "Kiểm tra phân bố nhãn, ảnh augment và so sánh nhãn thật với dự đoán trên validation."],
        ],
        widths=[4.2, 12.0],
    )
    paragraph(doc, "Các metric chính gồm precision (tỷ lệ dự đoán đúng trong các dự đoán đã báo), recall (tỷ lệ đối tượng thật được tìm thấy), mAP50 (AP tại IoU=0,50) và mAP50-95 (AP trung bình từ IoU=0,50 đến 0,95). mAP50-95 phản ánh yêu cầu định vị bbox chặt hơn. Loss được dùng theo dõi quá trình tối ưu, không so sánh trực tiếp giữa hai kiến trúc hoặc hai cấu hình loss khác nhau.")


def build_document() -> None:
    required_assets = [
        ASSETS / "so_do_khoi_ba_mo_hinh.png",
        ASSETS / "model1_input_frame.jpg",
        ASSETS / "model1_output_vehicle_boxes.jpg",
        ASSETS / "model2_input_vehicle_crop.jpg",
        ASSETS / "model2_output_plate_box.jpg",
        ASSETS / "model3_input_plate_crop.jpg",
        ASSETS / "model3_output_character_boxes.jpg",
        ASSETS / "frame_annotated_000010_243.jpg",
    ]
    missing = [str(path) for path in required_assets if not path.is_file()]
    if missing:
        raise FileNotFoundError("Thiếu ảnh minh họa: " + ", ".join(missing))

    doc = Document()
    configure_document(doc)
    doc.core_properties.title = "Tài liệu kỹ thuật - phần AI"
    doc.core_properties.subject = "Pipeline nhận diện phương tiện và biển số"
    doc.core_properties.author = "Nhóm phát triển AI"

    title = doc.add_paragraph(style="Title")
    title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    title.add_run("TÀI LIỆU KỸ THUẬT – PHẦN AI")
    subtitle = doc.add_paragraph()
    subtitle.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = subtitle.add_run("Hệ thống phát hiện phương tiện, phát hiện biển số và đọc ký tự")
    run.bold = True
    run.font.size = Pt(14)
    paragraph(doc, "Tài liệu mô tả pipeline AI đang được triển khai trong project, quy trình chuẩn bị dữ liệu và huấn luyện ba model, cùng cách các module inference trao đổi dữ liệu từ đầu vào đến kết quả cuối.")

    heading(doc, "MỤC LỤC", 1)
    add_toc_field(doc)
    bullets(doc, [
        "MỤC I. GIỚI THIỆU TỔNG QUAN",
        "MỤC II. HUẤN LUYỆN MÔ HÌNH",
        "MỤC III. CODE INFERENCE",
    ])
    page_break(doc)

    heading(doc, "MỤC I. GIỚI THIỆU TỔNG QUAN", 1)
    heading(doc, "1. Phạm vi hệ thống", 2)
    paragraph(doc, "Hệ thống nhận ảnh hoặc video giao thông, phát hiện phương tiện, xác định biển số nằm trên từng phương tiện và đọc chuỗi ký tự. Đối với video, kết quả của nhiều frame được gắn với cùng track_id và tổng hợp trước khi ghi results.json. Pipeline production sử dụng ba model YOLO độc lập; output của model trước tạo vùng ảnh đầu vào cho model sau.")
    paragraph(doc, "Các lớp của model phương tiện gồm person, bicycle, bus, car, motorcycle và truck. Nhánh đọc biển chỉ xử lý car, motorcycle, bus và truck. Person và bicycle có thể được model phát hiện nhưng không chuyển sang model biển số.")

    heading(doc, "2. Ba mô hình và luồng dữ liệu", 2)
    add_picture(doc, ASSETS / "so_do_khoi_ba_mo_hinh.png", "Hình 1. Sơ đồ khối ba model và nhánh tracking/voting.", 17.0)
    add_table(
        doc,
        ["Khối", "Input", "Output", "Vai trò trong pipeline"],
        [
            ["Model 1 – phát hiện phương tiện", "Frame đầy đủ", "class_id, class_name, confidence, bbox=[x1,y1,x2,y2]", "Tạo danh sách phương tiện. Với video, bbox và class được chuyển cho BoT-SORT để tạo/duy trì track_id; bbox đồng thời xác định vùng crop xe."],
            ["Model 2 – phát hiện biển số", "Danh sách crop xe đã padding và giới hạn trong frame", "confidence và bbox biển số theo crop xe, sau đó quy đổi về tọa độ frame", "Chọn tối đa một biển phù hợp cho từng track; loại biển quá nhỏ, trùng lặp hoặc không nằm hợp lý trong phương tiện."],
            ["Model 3 – đọc ký tự", "Crop biển số đã padding", "Nhãn ký tự, confidence và bbox từng ký tự", "Loại bbox ký tự chồng lặp, phân dòng, sắp xếp trái–phải, ghép chuỗi và kiểm tra định dạng biển số Việt Nam."],
            ["Tracking và voting", "Bbox phương tiện, track_id và các lần OCR theo frame", "Kết quả ổn định cho từng phương tiện", "Ổn định loại xe, gom các chuỗi cùng track_id, ưu tiên chuỗi đúng định dạng và chọn nhóm có tổng confidence ký tự lớn nhất."],
        ],
        widths=[3.2, 3.5, 4.2, 5.3],
    )

    heading(doc, "3. Ví dụ trực quan input và output", 2)
    paragraph(doc, "Ví dụ sử dụng video runs/api_pipeline/media_27924/downloads/2026-08-21-06-02-19-2.mp4. Frame tại 00:00:10.243 được tách bằng ffmpeg, sau đó chạy pipeline ảnh với cờ --save-crops. Bộ weight .pt tại pipeline/configs/mapillary.yaml được dùng cho phần minh họa vì output trung gian ổn định trên ảnh đơn.")
    code(doc, r'''
$ffmpeg -ss 00:00:10.243 `
  -i .\runs\api_pipeline\media_27924\downloads\2026-08-21-06-02-19-2.mp4 `
  -frames:v 1 -q:v 2 -y .\docs\_generated_assets\ai_rewrite_20260907\frame_input_000010_243.jpg

$env:PYTHONPATH = ".\pipeline\src"
.\.venv\Scripts\python.exe -m plate_pipeline `
  --image .\docs\_generated_assets\ai_rewrite_20260907\frame_input_000010_243.jpg `
  --output .\docs\_generated_assets\ai_rewrite_20260907\pipeline_runs_pt `
  --config .\pipeline\configs\mapillary.yaml --device 0 --save-crops
''')

    heading(doc, "3.1 Model 1 – từ frame đến bbox phương tiện", 3)
    add_picture_pair(
        doc,
        ASSETS / "model1_input_frame.jpg",
        "Input Model 1: frame đầy đủ tại 00:00:10.243.",
        ASSETS / "model1_output_vehicle_boxes.jpg",
        "Output Model 1: bbox xe máy được chọn để minh họa (track_id cục bộ #13).",
    )
    paragraph(doc, "Model 1 trả class motorcycle, confidence xấp xỉ 0,30 và bbox trong hệ tọa độ frame. Khi chạy video, BoT-SORT không sử dụng số thứ tự ảnh đơn này mà gán track_id bền vững qua các frame. Bbox phương tiện được nới thêm vehicle_padding=0,10 trước khi crop.")

    heading(doc, "3.2 Model 2 – từ crop phương tiện đến bbox biển số", 3)
    add_picture_pair(
        doc,
        ASSETS / "model2_input_vehicle_crop.jpg",
        "Input Model 2: crop xe máy tạo từ bbox phương tiện.",
        ASSETS / "model2_output_plate_box.jpg",
        "Output Model 2: bbox plate, confidence xấp xỉ 0,75.",
        width_cm=6.4,
    )
    paragraph(doc, "Tọa độ model biển số được trả theo crop xe. Pipeline cộng offset của crop để đưa bbox về frame gốc, kiểm tra kích thước tối thiểu 24×8 pixel và gán biển cho track chứa tâm biển. Bbox biển tiếp tục được nới plate_padding=0,10 để tạo input cho Model 3.")

    heading(doc, "3.3 Model 3 – từ crop biển đến chuỗi ký tự", 3)
    add_picture_pair(
        doc,
        ASSETS / "model3_input_plate_crop.jpg",
        "Input Model 3: crop biển số đã padding.",
        ASSETS / "model3_output_character_boxes.jpg",
        "Output Model 3: bbox và nhãn từng ký tự; kết quả frame là 29P/1387.",
        width_cm=7.0,
    )
    paragraph(doc, "Kết quả của một frame có thể thiếu hoặc nhầm ký tự do kích thước biển nhỏ, góc nghiêng và nén video. Dấu “/” trong hình biểu diễn hai dòng; chuỗi chuẩn hóa bỏ ký tự phân cách và khoảng trắng. Kết quả frame này là 29P1387 và chưa đạt mẫu biển xe máy đầy đủ, do đó chưa được chấp nhận làm kết quả cuối.")

    heading(doc, "3.4 Output toàn pipeline và vai trò voting", 3)
    add_picture(doc, ASSETS / "frame_annotated_000010_243.jpg", "Hình 2. Frame từ video đã có bbox xe, bbox biển, bbox ký tự và kết quả theo track.", 9.0)
    paragraph(doc, "Trong lần chạy video, phương tiện tương ứng thuộc track #156 và kết quả tổng hợp là 25P21387. Sự khác nhau giữa lần đọc đơn 29P1387 và kết quả video 25P21387 cho thấy pipeline không chốt biển theo một frame. Các observation có cùng normalized_text được gom nhóm; nhóm đúng định dạng được ưu tiên; tổng confidence ký tự của toàn nhóm là phiếu bầu; confidence cuối là trung bình của nhóm thắng.")

    page_break(doc)
    heading(doc, "MỤC II. HUẤN LUYỆN MÔ HÌNH", 1)
    heading(doc, "1. Quy ước dữ liệu YOLO dùng chung", 2)
    paragraph(doc, "Ba model đều dùng bài toán object detection của Ultralytics YOLO. Mỗi ảnh có một tệp TXT cùng tên. Mỗi dòng nhãn có cấu trúc <class_id> <x_center> <y_center> <width> <height>; bốn tọa độ được chuẩn hóa trong khoảng 0–1. Ảnh không có đối tượng hợp lệ vẫn giữ tệp TXT rỗng để tạo mẫu âm.")
    code(doc, r'''
<DATASET_ROOT>\
├── data.yaml
├── images\
│   ├── train\*.jpg
│   ├── val\*.jpg
│   └── test\*.jpg
└── labels\
    ├── train\*.txt
    ├── val\*.txt
    └── test\*.txt
''')
    paragraph(doc, "Việc chia dữ liệu thực hiện theo nguồn video/chuyến ghi hình thay vì chia ngẫu nhiên từng frame liên tiếp, nhằm tránh cùng một phương tiện hoặc cùng bối cảnh xuất hiện ở cả train và val/test. Bộ dữ liệu tự tạo được gán nhãn trực tiếp theo cùng cấu trúc YOLO.")

    heading(doc, "2. Mô hình phát hiện xe", 2)
    heading(doc, "2.1 Cấu trúc dữ liệu Mapillary theo YOLO", 3)
    paragraph(doc, "Bộ dữ liệu Mapillary được sử dụng ở trạng thái đã có cấu trúc YOLO, gồm ảnh và nhãn tương ứng cho từng split. Mỗi bbox được lưu trực tiếp trong tệp TXT theo định dạng <class_id> <x_center> <y_center> <width> <height>. Sáu lớp gồm person, bicycle, bus, car, motorcycle và truck. Ảnh không chứa đối tượng thuộc sáu lớp vẫn có thể giữ tệp nhãn rỗng làm mẫu âm.")
    add_table(
        doc,
        ["class_id", "Tên lớp", "Sử dụng trong pipeline"],
        [
            ["0", "person", "Phát hiện trên frame; không chuyển sang nhánh đọc biển số"],
            ["1", "bicycle", "Phát hiện trên frame; không chuyển sang nhánh đọc biển số"],
            ["2", "bus", "Phát hiện, tracking và chuyển crop sang model biển số"],
            ["3", "car", "Phát hiện, tracking và chuyển crop sang model biển số"],
            ["4", "motorcycle", "Phát hiện, tracking và chuyển crop sang model biển số"],
            ["5", "truck", "Phát hiện, tracking và chuyển crop sang model biển số"],
        ],
        widths=[2.0, 3.2, 10.8],
    )
    paragraph(doc, "Bộ Mapillary hiện có 18.000 ảnh train, 2.000 ảnh val và 5.000 ảnh test. Tỷ lệ trên toàn bộ ảnh là 72%/8%/20%; riêng phần có nhãn công khai dùng để tối ưu và validation là 90%/10%. Tập test chính thức không có nhãn công khai, do đó không dùng để tính mAP. Nếu dùng dữ liệu tự thu thập, tỷ lệ 80%/10%/10% được áp dụng khi có đủ nhãn test độc lập.")
    code(doc, r'''
mapillary_yolo_human_vehicles_yolo_v2\
├── data.yaml
├── images\
│   ├── train\*.jpg
│   ├── val\*.jpg
│   └── test\*.jpg
└── labels\train, val

# data.yaml
path: data/datasets/mapillary_yolo_human_vehicles_yolo_v2
train: images/train
val: images/val
test: images/test
names:
  0: person
  1: bicycle
  2: bus
  3: car
  4: motorcycle
  5: truck
''')
    paragraph(doc, "data.yaml là file cấu hình bắt buộc, khai báo thư mục gốc, vị trí các split và thứ tự lớp. Thứ tự class_id trong tệp nhãn phải khớp chính xác với names. Tập test Mapillary hiện chỉ có ảnh nên cấu trúc không yêu cầu labels/test. Bộ dữ liệu này được đưa trực tiếp vào model.train.")

    heading(doc, "2.2 Cấu hình và lệnh train mẫu", 3)
    code(doc, r'''
from ultralytics import YOLO

model = YOLO(r".\yolo26l.pt")
model.train(
    data=r"data\datasets\mapillary_yolo_human_vehicles_yolo_v2\data.yaml",
    project=r"runs\train", name="vehicle_mapillary_1280_rebuild",
    epochs=50, patience=8, imgsz=1280, batch=2,
    device=0, workers=4, amp=True, cache=False,
    seed=42, deterministic=True, optimizer="auto", cos_lr=True,
    cls_pw=0.25, hsv_h=0.0, hsv_s=0.0, hsv_v=0.0,
    degrees=0.0, translate=0.0, scale=0.0,
    flipud=0.0, fliplr=0.0, mosaic=0.0, mixup=0.0,
    val=True, plots=True,
)
''')
    code(doc, r'''
.\.venv\Scripts\python.exe .\train_vehicle.py
''')
    paragraph(doc, "imgsz=1280 được giữ để không làm mất phương tiện nhỏ trong frame dọc; batch=2 phù hợp lần chạy hiện tại và giảm tiếp xuống 1 nếu GPU hết bộ nhớ. Model production chỉ đưa car, motorcycle, bus và truck vào nhánh biển số, nhưng checkpoint Mapillary vẫn giữ đủ sáu lớp theo đúng contract.")
    add_training_output_section(doc)
    vehicle_plot = Path(r"runs\train\yolo26l_mapillary6_v2_1280p_pure_raw\results.png")
    if vehicle_plot.is_file():
        add_picture(doc, vehicle_plot, "Hình 3. Ví dụ results.png của lần train model phương tiện trong môi trường hiện tại.", 14.5)

    heading(doc, "3. Mô hình phát hiện biển số", 2)
    heading(doc, "3.1 Tạo dữ liệu và chia tập", 3)
    paragraph(doc, "Dữ liệu đầu vào là ảnh có phương tiện hoặc frame trích từ video. Mỗi biển số nhìn thấy được gán một bbox duy nhất với class_id=0. Cần giữ cả biển một dòng, hai dòng, xe máy, ô tô, biển nghiêng, nhỏ, mờ, chói, bị che một phần và ảnh âm không có biển. Các frame gần nhau của cùng video phải nằm cùng một split.")
    paragraph(doc, "Bộ dữ liệu hiện có gồm 2.036 ảnh train, 146 ảnh val và 73 ảnh test, tương ứng khoảng 90,3%/6,5%/3,2%; tổng cộng 2.255 ảnh và 2.998 bbox biển số. Đây là split hiện hữu của bộ Franceto và được giữ nguyên khi tái lập kết quả.")
    code(doc, r'''
vietnamese_license_plates_franceto\splits\
├── data_runtime.yaml
├── train\images, labels
├── val\images, labels
└── test\images, labels

# data_runtime.yaml
train: data/datasets/vietnamese_license_plates_franceto/splits/train/images
val: data/datasets/vietnamese_license_plates_franceto/splits/val/images
test: data/datasets/vietnamese_license_plates_franceto/splits/test/images
names:
  0: plate
''')
    paragraph(doc, "Tệp data.yaml gốc dùng tên Bien-so. Pipeline kiểm tra contract của model biển và chỉ chấp nhận một lớp có tên plate hoặc License_Plate. Vì vậy data_runtime.yaml đổi tên lớp 0 thành plate nhưng không thay đổi các tệp TXT.")
    bullets(doc, [
        "Kiểm tra mỗi ảnh có tệp TXT cùng tên; mỗi dòng có đúng năm giá trị.",
        "class_id luôn bằng 0; x_center, y_center, width và height nằm trong khoảng 0–1; width và height lớn hơn 0.",
        "Vẽ ngẫu nhiên nhãn lên ảnh để kiểm tra bbox không cắt mất viền biển hoặc bao quá nhiều nền.",
        "Đếm ảnh và bbox theo nguồn camera, thời tiết, thời gian, loại xe và kích thước biển để nhận biết mất cân bằng.",
    ])

    heading(doc, "3.2 Cấu hình và lệnh train mẫu", 3)
    code(doc, r'''
from ultralytics import YOLO

model = YOLO("yolo11s.pt")
model.train(
    data=r"data\datasets\vietnamese_license_plates_franceto\splits\data_runtime.yaml",
    project=r"runs\train", name="plate_detector_rebuild",
    epochs=100, patience=25, imgsz=640, batch=0.70,
    device=0, workers=4, pretrained=True, amp=True,
    optimizer="auto", cos_lr=True, mosaic=1.0, close_mosaic=10,
    mixup=0.05, fliplr=0.5, flipud=0.0, degrees=3.0,
    translate=0.10, scale=0.50, perspective=0.0005,
    hsv_h=0.015, hsv_s=0.70, hsv_v=0.40,
    seed=42, deterministic=True, save_period=10, plots=True,
)
''')
    code(doc, r'''
.\.venv\Scripts\python.exe .\train_plate.py
''')
    paragraph(doc, "Sau train, model phải được mở lại và kiểm tra model.names={0: 'plate'}. best.pt được đưa vào models.plate của config inference. last.pt chỉ dùng resume. Bộ weight production plate__yolo11l__morsetech-huggingface-v1l.pt có lớp License_Plate; dữ liệu gốc tạo weight này không nằm trong bộ dữ liệu nội bộ, vì vậy lệnh trên tạo model YOLO11s thay thế chứ không tái tạo byte-for-byte checkpoint production.")
    add_training_output_section(doc)

    heading(doc, "4. Mô hình đọc biển số", 2)
    heading(doc, "4.1 Tạo dữ liệu ký tự và chia tập", 3)
    paragraph(doc, "Đầu vào là crop biển số. Mỗi số hoặc chữ được gán bbox riêng và class_id theo đúng thứ tự 31 lớp. Không tạo một lớp cho toàn bộ chuỗi biển; thứ tự đọc được xác định từ vị trí bbox ở giai đoạn inference. Ảnh cần bao phủ biển một dòng, hai dòng, ký tự dính, mờ, nghiêng, ngược sáng và các cặp dễ nhầm như 0/O, 1/I, 2/Z, 5/S, 8/B.")
    paragraph(doc, "Bộ dữ liệu hiện có gồm 2.560 ảnh train, 548 ảnh val và 550 ảnh test; tỷ lệ xấp xỉ 70%/15%/15%; tổng cộng 3.658 ảnh và 30.976 bbox ký tự. Split được giữ cố định để so sánh các lần train.")
    code(doc, r'''
dataset_number_plate\
├── data.yaml
├── images\train, val, test
└── labels\train, val, test

# data.yaml
path: data/datasets/dataset_number_plate
train: images/train
val: images/val
test: images/test
names:
  0: '0'
  1: '1'
  2: '2'
  3: '3'
  4: '4'
  5: '5'
  6: '6'
  7: '7'
  8: '8'
  9: '9'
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
    paragraph(doc, "Thứ tự lớp trong data.yaml là contract bắt buộc. Nếu thay đổi thứ tự, model vẫn chạy nhưng nhãn ký tự trả về sai. Trước train cần kiểm tra ảnh–nhãn cùng tên, không có bbox vượt biên, ký tự không bị gán trùng và các lớp hiếm có đủ mẫu ở train và val.")

    heading(doc, "4.2 Cấu hình và lệnh train mẫu", 3)
    code(doc, r'''
from ultralytics import YOLO

model = YOLO("yolo11l.pt")
model.train(
    data=r"data\datasets\dataset_number_plate\data.yaml",
    project=r"runs\train", name="plate_char_yolo11l_rebuild",
    epochs=100, patience=100, imgsz=640, batch=10,
    device=0, workers=8, pretrained=True, amp=True, cache="disk",
    optimizer="auto", mosaic=1.0, close_mosaic=10,
    fliplr=0.5, flipud=0.0, translate=0.10, scale=0.50,
    hsv_h=0.015, hsv_s=0.70, hsv_v=0.40,
    seed=0, deterministic=True, plots=True,
)
''')
    code(doc, r'''
.\.venv\Scripts\python.exe .\train_characters.py
''')
    paragraph(doc, "Lần train plate_char_yolo11l_b16-2 hiện có đạt precision 0,9838, recall 0,9855, mAP50 0,99114 và mAP50-95 0,98713 ở epoch 100 trên val. Các số liệu này chỉ là mốc của đúng split và đúng bộ dữ liệu; đánh giá production cần bổ sung video thực tế, đặc biệt biển nhỏ và nén mạnh.")
    add_training_output_section(doc)
    char_plot = Path(r"runs\train\plate_char_yolo11l_b16-2\results.png")
    if char_plot.is_file():
        add_picture(doc, char_plot, "Hình 4. results.png của lần train model ký tự plate_char_yolo11l_b16-2.", 14.5)

    heading(doc, "5. Cấu hình đưa ba model vào inference", 2)
    paragraph(doc, "Sau khi chọn best.pt của từng model, ba đường dẫn và toàn bộ ngưỡng runtime được khai báo trong một YAML. Đường dẫn tương đối được resolve theo thư mục chứa YAML. Bản production hiện dùng .engine FP16; bản .pt dùng kiểm thử và tạo ví dụ ảnh.")
    code(doc, r'''
models:
  object: ../../../weights/object/pt/object__yolo26l__mapillary6_1280p.pt
  plate: ../../../weights/plate/pt/plate__yolo11l__morsetech-huggingface-v1l.pt
  characters: ../../../weights/character/pt/character__yolo11l__plate_char_b16.pt

tracker:
  config: botsort_portable.yaml

runtime:
  device: "0"
  frame_stride: 1
  save_video: false
  precision: fp16
  prefetch_frames: 8
  microbatch_frames: 4
  profile: true

object: {imgsz: 1280, conf: 0.10, iou: 0.70, max_det: 300}
plate:
  imgsz: 640
  conf: 0.25
  iou: 0.50
  vehicle_padding: 0.10
  plate_padding: 0.10
  scan_every_n_frames: 1
  min_width: 24
  min_height: 8
  batch_size: 8
characters: {imgsz: 640, conf: 0.25, iou: 0.50, batch_size: 8}
aggregation:
  min_character_confidence: 0.35
''')
    paragraph(doc, "Tracker dùng pipeline/configs/botsort_portable.yaml hoặc botsort_tensorrt_reid.yaml. Các trường chính gồm tracker_type, track_high_thresh, track_low_thresh, new_track_thresh, track_buffer, match_thresh, gmc_method, proximity_thresh, appearance_thresh, with_reid và model. File tracker phải đi cùng bản release vì thay ngưỡng có thể đổi track_id và kết quả voting dù ba checkpoint không đổi.")

    page_break(doc)
    heading(doc, "MỤC III. CODE INFERENCE", 1)
    heading(doc, "1. Cấu trúc code", 2)
    code(doc, r'''
pipeline\
├── configs\
│   ├── default.yaml
│   ├── mapillary.yaml
│   └── botsort_tensorrt_reid.yaml
└── src\plate_pipeline\
    ├── cli.py           # nhận tham số dòng lệnh
    ├── config.py        # đọc/kiểm tra YAML
    ├── models.py        # load model, batch predict
    ├── video.py         # đọc frame, timestamp, render video
    ├── tracking.py      # YOLO track + BoT-SORT
    ├── plate_reader.py  # crop xe, detect biển, crop biển, OCR
    ├── aggregation.py   # voting và chốt kết quả theo track
    ├── image.py         # pipeline ảnh đơn
    ├── pipeline.py      # pipeline video hai pass
    └── schemas.py       # bbox và các record trung gian/đầu ra

API\process_video_api_gpu.py   # entry point worker/API production
''')

    heading(doc, "2. Luồng xử lý từ đầu đến cuối", 2)
    paragraph(doc, "Tham chiếu: github.")

    heading(doc, "2.1 Nhận tham số và nạp cấu hình", 3)
    paragraph(doc, "CLI yêu cầu một trong hai nguồn --input hoặc --image, cùng --output và --config. Các cờ --device, --detect-plates-only, --save-crops và --save-video điều chỉnh runtime. main() chọn ImagePlatePipeline hoặc VideoPlatePipeline và truyền nguyên các cờ vào run().")

    heading(doc, "2.2 Nạp ba model và kiểm tra contract", 3)
    paragraph(doc, "YoloModelBundle kiểm tra đường dẫn, load từng checkpoint, đọc names, xác nhận số lớp/tên lớp và tính SHA-256. Ba model được giữ trong một bundle để tái sử dụng trong toàn bộ lần chạy. Model plate và character chạy theo batch crop; model object chạy predict trên ảnh đơn hoặc model.track trên video.")

    heading(doc, "2.3 Đọc video thành frame", 3)
    paragraph(doc, "VideoReader mở nguồn local hoặc HTTP/RTSP, lấy width, height, fps và frame_count. Mỗi frame được đóng gói thành FramePacket gồm frame_index, timestamp_seconds và mảng ảnh. Nếu metadata thời gian không tăng, timestamp được thay bằng frame_index/fps. prefetch_frames cho phép luồng decode chạy trước inference.")

    heading(doc, "2.4 Phát hiện và tracking phương tiện", 3)
    paragraph(doc, "ObjectTracker gọi object_model.track() với persist=True và config BoT-SORT. Mỗi output được chuẩn hóa thành TrackDetection gồm track_id, class_id, class_name, confidence, bbox, frame_index và timestamp_seconds. Chỉ bốn lớp có biển đi tiếp. Confidence của class được cộng theo toàn track để stable_class() chọn loại phương tiện ổn định.")

    heading(doc, "2.5 Crop phương tiện và phát hiện biển", 3)
    paragraph(doc, "PlateReader lọc track hợp lệ theo class và scan_every_n_frames, nới bbox phương tiện theo vehicle_padding rồi crop. Tất cả crop xe trong batch được gửi tới predict_plates(). Bbox plate cục bộ được cộng offset về frame gốc, lọc theo min_width/min_height, loại ứng viên trùng, gán về track chứa tâm biển và giữ ứng viên tốt nhất của từng track.")

    heading(doc, "2.6 Crop biển và đọc ký tự", 3)
    paragraph(doc, "read_many() dùng kết quả Model 2 để crop biển với plate_padding. Danh sách crop biển được gửi tới predict_characters(). Với từng biển, Model 3 trả CharacterDetection gồm label, confidence và bbox theo tọa độ crop biển. create_ocr_observation() ghép chuỗi, tính confidence trung bình, quality_score, chuẩn hóa và kiểm tra định dạng.")
    paragraph(doc, "Ghi chú triển khai: Cờ --save-crops ở pipeline ảnh hiện mới gán writer cho vehicle_crop_callback; plate_crop_callback vẫn để None, mặc dù PlateReader có hỗ trợ callback này. Vì vậy CLI hiện lưu crop xe; bộ hình trong tài liệu ghi thêm crop biển qua callback của PlateReader để thể hiện đúng input Model 3.", lead="Ghi chú triển khai: ")

    heading(doc, "2.7 Ghép ký tự và kiểm tra biển Việt Nam", 3)
    paragraph(doc, "Các bbox ký tự chồng lặp theo phương ngang được loại; ký tự còn lại được phân thành một hoặc hai dòng từ vị trí y, sắp xếp theo x trong từng dòng và ghép dòng trên trước dòng dưới. Một số ký tự dễ nhầm được hiệu chỉnh theo vị trí cú pháp. Chuỗi được viết hoa, bỏ ký tự ngoài A–Z/0–9 và kiểm tra regex riêng cho ô tô hoặc xe máy.")

    heading(doc, "2.8 Gom observation và voting theo thời gian", 3)
    paragraph(doc, "Aggregator giữ tối đa một observation cho mỗi track/frame để một frame không làm tăng phiếu nhiều lần. Với từng track, observation được nhóm theo normalized_text. Nếu có nhóm đúng định dạng thì chỉ các nhóm hợp lệ được xếp hạng. Điểm vote là tổng mean character confidence của các observation trong nhóm; tie-break lần lượt dùng mean, số lần xuất hiện, frame tốt nhất và chuỗi. Kết quả chỉ accepted khi đúng định dạng và confidence trung bình của nhóm thắng đạt min_character_confidence=0,35.")
    paragraph(doc, "Các track ngắn hơn min_track_duration_seconds có thể bị loại. Hai track có cùng biển chỉ được gộp thành một phương tiện khi khoảng tồn tại không chồng nhau; các track đồng thời không bị gộp dù OCR giống nhau. Track unknown không được gộp.")

    heading(doc, "2.9 Render và ghi output", 3)
    paragraph(doc, "Pipeline video chạy hai pass khi cần annotated.mp4. Pass 1 thực hiện inference và lưu kết quả theo frame; sau finalize, pass 2 đọc lại video, lấy quyết định toàn cục theo track_id và vẽ nhãn ổn định lên toàn bộ quãng xuất hiện. results.json chứa dữ liệu nghiệp vụ; performance.json chứa thời gian từng stage và thống kê batch khi runtime.profile=true.")
    code(doc, r'''
runs\<video>_<run_id>\
├── results.json
├── performance.json
├── annotated.mp4        # chỉ có khi bật save_video
└── crops\               # chỉ có khi bật save_crops
''')
    code(doc, r'''
[
  {
    "object_id": 156,
    "class": "motorcycle",
    "note": "25P21387",
    "start_time_ms": 10310,
    "end_time_ms": 10576,
    "thumbnail": "uploads/ai_events/156.jpg",
    "detections": [
      {"time_ms": 10410, "conf": 0.72, "bbox": [542.3, 624.7, 677.9, 774.4]}
    ]
  }
]
''')

    heading(doc, "3. Trình tự chạy", 2)
    code(doc, r'''
cd .
.\.venv\Scripts\python.exe API\process_video_api_gpu.py --dry-run

$env:PYTHONPATH = ".\pipeline\src"
.\.venv\Scripts\python.exe -m plate_pipeline `
  --input "samples\input.mp4" `
  --output ".\runs" `
  --config ".\pipeline\configs\default.yaml" `
  --device 0 --save-video --save-crops
''')
    bullets(doc, [
        "Dry-run phải xác nhận ba model và tracker tồn tại, contract lớp phù hợp và TensorRT manifest hợp lệ nếu dùng .engine.",
        "Chạy một video thử đại diện trước; kiểm tra results.json, performance.json, annotated.mp4 và crop xe.",
        "Đối chiếu track_id trên các frame, bbox biển, thứ tự ký tự, chuỗi accepted/unknown và timestamp.",
        "Entry point production API/process_video_api_gpu.py tạo pipeline, gọi inference và điều phối các giai đoạn prepare, inference và publish.",
    ])

    heading(doc, "4. Kiểm tra trước khi đưa vào production", 2)
    bullets(doc, [
        "Ba checkpoint đúng đường dẫn, đúng tên lớp và có SHA-256 được lưu trong manifest/release note.",
        "Model object đúng thứ tự sáu lớp; model plate có một lớp plate hoặc License_Plate; model ký tự đúng 31 lớp và đúng thứ tự.",
        "config YAML và tracker YAML được đóng gói cùng phiên bản code; mọi đường dẫn tương đối resolve đúng.",
        "Video dọc/ngang giữ đúng orientation; fps và timestamp hợp lệ; output video đủ số frame và có thể mở lại.",
        "Tập regression có biển một dòng, hai dòng, biển nhỏ, mờ, chói, nghiêng, bị che; có trường hợp hai xe gần nhau và track bị gián đoạn.",
        "Ngưỡng confidence và min_track_duration được xác lập từ PR/F1 curve và video thực tế, không chỉ từ metric validation.",
        "Không trộn dữ liệu train với val/test theo các frame liên tiếp của cùng video.",
    ])

    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    doc.save(OUTPUT)

    with ZipFile(OUTPUT) as archive:
        bad = archive.testzip()
        if bad is not None:
            raise RuntimeError(f"DOCX hỏng tại entry: {bad}")
    reopened = Document(OUTPUT)
    if len(reopened.paragraphs) < 120 or len(reopened.inline_shapes) < 8:
        raise RuntimeError("DOCX tạo ra thiếu nội dung hoặc ảnh")
    print(
        f"VALID: {OUTPUT} | {OUTPUT.stat().st_size} bytes | "
        f"paragraphs={len(reopened.paragraphs)} | tables={len(reopened.tables)} | "
        f"pictures={len(reopened.inline_shapes)}"
    )


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    build_document()
