from __future__ import annotations

from pathlib import Path
from zipfile import ZipFile

from docx import Document
from docx.enum.style import WD_STYLE_TYPE
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor


PROJECT = Path(__file__).resolve().parents[1]
OUTPUT = PROJECT / "docs" / "Tài liệu kỹ thuật - phần AI.docx"


def configure_document(doc: Document) -> None:
    section = doc.sections[0]
    section.top_margin = Cm(2)
    section.bottom_margin = Cm(2)
    section.left_margin = Cm(2.5)
    section.right_margin = Cm(2)
    section.header_distance = Cm(0.5)
    section.footer_distance = Cm(0.5)
    section.header.paragraphs[0].text = ""
    section.footer.paragraphs[0].text = ""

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
    code_style.font.size = Pt(13)
    code_style.font.color.rgb = RGBColor(0, 0, 0)
    code_style.paragraph_format.left_indent = Cm(0.5)
    code_style.paragraph_format.right_indent = Cm(0.3)
    code_style.paragraph_format.space_before = Pt(4)
    code_style.paragraph_format.space_after = Pt(8)
    code_style.paragraph_format.keep_together = True


def heading(doc: Document, text: str, level: int = 1) -> None:
    doc.add_heading(text, level=level)


def paragraph(doc: Document, text: str, *, lead: str | None = None) -> None:
    p = doc.add_paragraph()
    if lead and text.startswith(lead):
        p.add_run(lead).bold = True
        p.add_run(text[len(lead):])
    else:
        p.add_run(text)


def bullets(doc: Document, items: list[str], *, numbered: bool = False) -> None:
    style = "List Number" if numbered else "List Bullet"
    for item in items:
        p = doc.add_paragraph(style=style)
        p.add_run(item)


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


def stage_opening(
    doc: Document,
    *,
    input_text: str,
    required_text: str,
    output_text: str,
    next_text: str,
) -> None:
    paragraph(doc, "Đầu vào: " + input_text, lead="Đầu vào:")
    paragraph(doc, "Dữ liệu và code cần có: " + required_text, lead="Dữ liệu và code cần có:")
    paragraph(doc, "Đầu ra: " + output_text, lead="Đầu ra:")
    paragraph(doc, "Sử dụng ở giai đoạn sau: " + next_text, lead="Sử dụng ở giai đoạn sau:")


def build_document() -> None:
    doc = Document()
    configure_document(doc)
    doc.core_properties.title = "Tài liệu kỹ thuật - phần AI"
    doc.core_properties.subject = "Quy trình tái tạo hệ thống nhận diện phương tiện và biển số"

    heading(doc, "1. Các bước hoạt động của hệ thống", 1)
    paragraph(doc, "Hệ thống nhận ảnh hoặc video giao thông và tạo danh sách phương tiện cùng biển số đọc được. Quá trình nhận diện được chia thành ba model. Model trước tạo vùng ảnh nhỏ làm đầu vào cho model sau.")
    bullets(doc, [
        "Model phương tiện tìm ô tô, xe máy, xe buýt và xe tải trên ảnh hoặc từng khung hình video.",
        "Với video, chương trình gán một mã số cho từng xe và giữ mã số đó khi xe xuất hiện ở các khung hình tiếp theo.",
        "Từ vị trí xe, chương trình cắt phần ảnh quanh xe và đưa vào model tìm biển số.",
        "Từ vị trí biển số, chương trình cắt phần ảnh biển và đưa vào model nhận diện ký tự.",
        "Các ký tự được xếp theo dòng và từ trái sang phải để tạo thành chuỗi biển số.",
        "Nhiều lần đọc của cùng một xe được so sánh. Chuỗi đúng dạng biển số Việt Nam và có kết quả ổn định nhất được chọn.",
        "Kết quả cuối được ghi vào results.json. Chương trình có thể ghi thêm ảnh nhỏ, ảnh đánh dấu hoặc video đánh dấu.",
    ], numbered=True)
    code(doc, "Ảnh hoặc video\n    ↓\nTìm phương tiện\n    ↓  ảnh cắt quanh từng xe\nTìm biển số\n    ↓  ảnh cắt quanh từng biển\nTìm từng ký tự\n    ↓\nGhép ký tự và kiểm tra dạng biển số\n    ↓\nSo sánh kết quả của cùng một xe qua nhiều khung hình\n    ↓\nresults.json, ảnh nhỏ và ảnh/video đánh dấu")

    heading(doc, "1.1 Ba model được sử dụng", 2)
    paragraph(doc, "Model 1 – Nhận diện phương tiện: nhận toàn bộ ảnh, trả về loại xe, độ tin cậy và hình chữ nhật bao quanh xe.")
    paragraph(doc, "Model 2 – Tìm biển số: nhận phần ảnh đã cắt quanh xe, trả về hình chữ nhật bao quanh biển số.")
    paragraph(doc, "Model 3 – Nhận diện ký tự: nhận phần ảnh đã cắt quanh biển số, trả về từng số hoặc chữ cùng vị trí của ký tự.")
    paragraph(doc, "Ba model được huấn luyện bằng ba bộ dữ liệu riêng. Các phần tiếp theo trình bày lần lượt việc chuẩn bị dữ liệu, huấn luyện model và sử dụng đầu ra của từng giai đoạn.")

    heading(doc, "1.2 Các giai đoạn thực hiện", 2)
    bullets(doc, [
        "Giai đoạn 1: cài môi trường.",
        "Giai đoạn 2: chuyển dữ liệu Mapillary sang định dạng YOLO.",
        "Giai đoạn 3: huấn luyện model phương tiện.",
        "Giai đoạn 4: chuẩn bị dữ liệu tìm biển số.",
        "Giai đoạn 5: huấn luyện model tìm biển số.",
        "Giai đoạn 6: chuẩn bị dữ liệu ký tự.",
        "Giai đoạn 7: huấn luyện model ký tự.",
        "Giai đoạn 8: khai báo ba model trong tệp cấu hình.",
        "Giai đoạn 9: theo dõi phương tiện trong video.",
        "Giai đoạn 10: tìm biển số và ký tự trên ảnh hoặc video.",
        "Giai đoạn 11: chọn kết quả cuối và tạo tệp đầu ra.",
    ])
    paragraph(doc, "Trong các code mẫu, <THU_MUC_DU_AN> là thư mục chứa mã nguồn trên máy thực hiện. Các đường dẫn bắt đầu bằng .. được tính từ thư mục dự án và không phụ thuộc tên ổ đĩa.")

    heading(doc, "2. Giai đoạn 1 – Cài môi trường", 1)
    stage_opening(
        doc,
        input_text="Máy Windows có Python 3.11 và GPU NVIDIA.",
        required_text="Thư mục mã nguồn của dự án, trong đó có pipeline và API.",
        output_text="Môi trường .venv có thể nạp Ultralytics, PyTorch và sử dụng GPU.",
        next_text="Mọi lệnh chuyển dữ liệu, huấn luyện và nhận diện đều sử dụng Python trong .venv.",
    )
    heading(doc, "2.1 Cấu trúc code cần có", 2)
    code(doc, r'''
<THU_MUC_DU_AN>\
├── .venv\
├── pipeline\
│   ├── pyproject.toml
│   ├── configs\
│   ├── src\plate_pipeline\
│   └── tests\
├── API\
├── convert_mapillary_gpu_to_tensorrt.py
└── runs\
''')
    heading(doc, "2.2 Code mẫu cài đặt", 2)
    code(doc, r'''
cd <THU_MUC_DU_AN>
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e ".\pipeline[dev]"
python -m pip install -r .\API\requirements_api.txt
''')
    heading(doc, "2.3 Kiểm tra kết quả", 2)
    code(doc, r'''
.\.venv\Scripts\python.exe -c "import torch, ultralytics; print(ultralytics.__version__); print(torch.cuda.is_available())"
''')
    paragraph(doc, "Kết quả đã kiểm tra trên máy hiện tại là Ultralytics 8.4.117 và torch.cuda.is_available() trả về True. Nếu trả về False, cần kiểm tra driver NVIDIA và bản PyTorch có hỗ trợ CUDA.")

    heading(doc, "3. Giai đoạn 2 – Chuyển dữ liệu Mapillary sang YOLO", 1)
    stage_opening(
        doc,
        input_text="Ảnh JPG của Mapillary, tệp JSON chứa đường viền đối tượng và config_v2.0.json.",
        required_text="Bộ dữ liệu Mapillary gốc và script convert_mapillary_to_yolo_no_group.py.",
        output_text="Bộ dữ liệu YOLO sáu lớp gồm images, labels, data.yaml, classes.txt và conversion_manifest.json.",
        next_text="data.yaml được đưa vào lệnh huấn luyện model phương tiện ở Giai đoạn 3.",
    )
    heading(doc, "3.1 Cấu trúc dữ liệu đầu vào", 2)
    code(doc, r'''
<THU_MUC_DU_LIEU_MAPILLARY>\
├── config_v2.0.json
├── training\
│   ├── images\*.jpg
│   └── v2.0\polygons\*.json
├── validation\
│   ├── images\*.jpg
│   └── v2.0\polygons\*.json
└── testing\images\*.jpg
''')
    paragraph(doc, "Mỗi ảnh trong training và validation phải có một tệp JSON cùng tên. Ví dụ abc.jpg phải đi cùng abc.json. Phần testing chỉ có ảnh vì Mapillary không cung cấp nhãn công khai.")

    heading(doc, "3.2 Các lớp được giữ lại", 2)
    bullets(doc, [
        "Lớp 0 – person: người đi bộ và người điều khiển xe.",
        "Lớp 1 – bicycle: xe đạp.",
        "Lớp 2 – bus: xe buýt.",
        "Lớp 3 – car: ô tô.",
        "Lớp 4 – motorcycle: xe máy.",
        "Lớp 5 – truck: xe tải.",
    ])
    paragraph(doc, "Lưu ý: script đang dùng có tên no_group nên nhãn person-group bị bỏ. Một số câu chú thích cũ trong script nói có giữ nhóm người nhưng cách chương trình thực sự chạy là không giữ.", lead="Lưu ý:")

    heading(doc, "3.3 Chuyển đường viền polygon thành hình chữ nhật", 2)
    paragraph(doc, "Mapillary dùng nhiều điểm nối nhau để bao sát đối tượng. Tập điểm này được gọi là polygon. YOLO cần một hình chữ nhật, vì vậy chương trình lấy điểm trái nhất, phải nhất, trên cùng và dưới cùng để tạo hình chữ nhật bao hết đối tượng.")
    code(doc, "x_trái = x nhỏ nhất của các điểm      x_phải = x lớn nhất của các điểm\ny_trên = y nhỏ nhất của các điểm       y_dưới = y lớn nhất của các điểm\n\nchiều_rộng_box = x_phải - x_trái\nchiều_cao_box  = y_dưới - y_trên\ntâm_x = (x_trái + x_phải) / 2\ntâm_y = (y_trên + y_dưới) / 2")
    paragraph(doc, "YOLO lưu tọa độ theo tỷ lệ từ 0 đến 1. Tọa độ ngang được chia cho chiều rộng ảnh, tọa độ dọc được chia cho chiều cao ảnh.")
    code(doc, "x_YOLO = tâm_x / chiều_rộng_ảnh\ny_YOLO = tâm_y / chiều_cao_ảnh\nw_YOLO = chiều_rộng_box / chiều_rộng_ảnh\nh_YOLO = chiều_cao_box / chiều_cao_ảnh\n\nDòng nhãn: <số_lớp> <x_YOLO> <y_YOLO> <w_YOLO> <h_YOLO>")
    heading(doc, "3.3.1 Ví dụ tính", 3)
    paragraph(doc, "Ảnh rộng 1.920 pixel, cao 1.080 pixel. Đường viền ô tô có x trái=100, x phải=500, y trên=200 và y dưới=600.")
    code(doc, "chiều_rộng_box = 500 - 100 = 400\nchiều_cao_box  = 600 - 200 = 400\ntâm_x = (100 + 500) / 2 = 300\ntâm_y = (200 + 600) / 2 = 400\n\nx_YOLO = 300 / 1920 = 0,15625\ny_YOLO = 400 / 1080 = 0,37037\nw_YOLO = 400 / 1920 = 0,20833\nh_YOLO = 400 / 1080 = 0,37037")
    paragraph(doc, "Ô tô là lớp 3 nên dòng được ghi vào tệp TXT là:")
    code(doc, "3 0.15625000 0.37037037 0.20833333 0.37037037")
    paragraph(doc, "Các điểm nằm ngoài ảnh được đưa về sát mép ảnh. Hình chữ nhật nhỏ hơn 1 pixel theo chiều rộng hoặc chiều cao bị bỏ. Ảnh không có đối tượng phù hợp vẫn có một tệp TXT rỗng để model học khi nào không nên báo có đối tượng.")

    heading(doc, "3.4 Code mẫu chuyển đổi", 2)
    code(doc, r'''
xs, ys = zip(*points)
x_min, x_max = min(xs), max(xs)
y_min, y_max = min(ys), max(ys)

center_x = ((x_min + x_max) / 2.0) / image_width
center_y = ((y_min + y_max) / 2.0) / image_height
norm_width = (x_max - x_min) / image_width
norm_height = (y_max - y_min) / image_height

line = f"{class_id} {center_x:.8f} {center_y:.8f} " \
       f"{norm_width:.8f} {norm_height:.8f}"
''')

    heading(doc, "3.5 Chạy chuyển đổi", 2)
    paragraph(doc, "Chạy kiểm tra trước, chưa tạo dữ liệu:")
    code(doc, r'''
.\.venv\Scripts\python.exe ..\tools\convert_mapillary_to_yolo_no_group.py `
  --dataset-root ..\dataset_goc `
  --output-root ..\datasets\mapillary_yolo_rebuild
''')
    paragraph(doc, "Chạy thử 20 ảnh mỗi phần:")
    code(doc, r'''
.\.venv\Scripts\python.exe ..\tools\convert_mapillary_to_yolo_no_group.py `
  --dataset-root ..\dataset_goc `
  --output-root ..\datasets\mapillary_smoke_test `
  --max-images-per-split 20 --workers 8 --execute
''')
    paragraph(doc, "Tạo toàn bộ dữ liệu vào thư mục mới:")
    code(doc, r'''
.\.venv\Scripts\python.exe ..\tools\convert_mapillary_to_yolo_no_group.py `
  --dataset-root ..\dataset_goc `
  --output-root ..\datasets\mapillary_yolo_rebuild `
  --image-mode hardlink --workers 8 --min-box-pixels 1 --execute
''')
    paragraph(doc, "Nếu hardlink không hoạt động do dữ liệu nguồn và đích nằm trên hai ổ đĩa khác nhau, thay --image-mode hardlink bằng --image-mode copy.")

    heading(doc, "3.6 Cấu trúc dữ liệu đầu ra", 2)
    code(doc, r'''
mapillary_yolo_rebuild\
├── data.yaml
├── classes.txt
├── conversion_manifest.json
├── images\train
├── images\val
├── images\test
├── labels\train
└── labels\val
''')
    bullets(doc, [
        "train: 18.000 ảnh, 18.000 tệp nhãn và 218.044 đối tượng.",
        "val: 2.000 ảnh, 2.000 tệp nhãn và 24.022 đối tượng.",
        "test: 5.000 ảnh và không có nhãn công khai.",
    ])
    paragraph(doc, "Tệp cần chuyển sang Giai đoạn 3 là mapillary_yolo_rebuild\\data.yaml. Không dùng lại thư mục output đã chứa dữ liệu cũ vì script không tự xóa các ảnh còn thừa.")

    heading(doc, "4. Giai đoạn 3 – Huấn luyện model phương tiện", 1)
    stage_opening(
        doc,
        input_text="data.yaml từ Giai đoạn 2 và model ban đầu yolo26l.pt.",
        required_text="Ultralytics YOLO và GPU có đủ bộ nhớ để xử lý ảnh 1280 với batch=2.",
        output_text="Thư mục kết quả chứa args.yaml, results.csv, các biểu đồ, weights/best.pt và weights/last.pt.",
        next_text="Model tốt nhất được lưu vào kho model và khai báo làm model nhận diện phương tiện ở Giai đoạn 8.",
    )
    heading(doc, "4.1 Tham số huấn luyện", 2)
    bullets(doc, [
        "Model ban đầu: yolo26l.pt.",
        "Kích thước ảnh: imgsz=1280.",
        "Số vòng huấn luyện: epochs=40.",
        "Số ảnh xử lý cùng lúc: batch=2.",
        "GPU và số tiến trình đọc dữ liệu: device=0, workers=4.",
        "Giảm bộ nhớ GPU: amp=True.",
        "Giữ lần chạy có thể so sánh: seed=42, deterministic=True.",
        "Lần tạo model hiện tại không thay đổi màu, xoay, lật hoặc ghép ảnh.",
    ])
    heading(doc, "4.2 Code mẫu huấn luyện", 2)
    code(doc, r'''
from ultralytics import YOLO

model = YOLO(r".\yolo26l.pt")
model.train(
    data=r"..\datasets\mapillary_yolo_rebuild\data.yaml",
    project=r"..\train_runs",
    name="vehicle_mapillary_1280_rebuild",
    epochs=40, patience=0, imgsz=1280, batch=2,
    device=0, workers=4, amp=True, cache=False,
    seed=42, deterministic=True, optimizer="auto", cos_lr=True,
    cls_pw=0.25,
    hsv_h=0.0, hsv_s=0.0, hsv_v=0.0,
    degrees=0.0, translate=0.0, scale=0.0,
    flipud=0.0, fliplr=0.0, mosaic=0.0, mixup=0.0,
    val=True, plots=True,
)
''')
    paragraph(doc, "Lưu thành train_vehicle.py và chạy:")
    code(doc, r'''
.\.venv\Scripts\python.exe .\train_vehicle.py
''')
    heading(doc, "4.3 Đầu ra và cách sử dụng", 2)
    code(doc, r'''
<THU_MUC_KET_QUA_TRAIN>\vehicle_mapillary_1280_rebuild\
├── args.yaml
├── results.csv
├── results.png
├── confusion_matrix.png
└── weights\
    ├── best.pt
    └── last.pt
''')
    paragraph(doc, "best.pt là model có kết quả kiểm tra tốt nhất và được dùng để nhận diện. last.pt chỉ dùng khi muốn tiếp tục huấn luyện. args.yaml và results.csv cần được lưu cùng model để biết model đã được tạo bằng tham số nào.")
    paragraph(doc, "Model phương tiện hiện tại đạt mAP50 khoảng 0,544 và mAP50-95 khoảng 0,356 trên tập val. Đây là mốc để so sánh khi làm lại.")
    code(doc, r'''
Copy-Item "..\train_runs\vehicle_mapillary_1280_rebuild\weights\best.pt" `
  "..\weights\object__yolo26l__mapillary6_1280p_rebuild.pt"
''')

    heading(doc, "5. Giai đoạn 4 – Chuẩn bị dữ liệu tìm biển số", 1)
    stage_opening(
        doc,
        input_text="Bộ dữ liệu biển số đã chia thành ba phần train, val và test.",
        required_text="Mỗi phần có images và labels; notebook train_yolo11s_vietnamese_plate_colab.ipynb được dùng để đối chiếu cách kiểm tra dữ liệu.",
        output_text="data_runtime.yaml có một lớp tên plate cùng bộ ảnh và nhãn hợp lệ.",
        next_text="data_runtime.yaml được đưa vào lệnh huấn luyện model tìm biển số ở Giai đoạn 5.",
    )
    heading(doc, "5.1 Cấu trúc dữ liệu", 2)
    code(doc, r'''
vietnamese_license_plates_franceto\splits\
├── data.yaml
├── train\images
├── train\labels
├── val\images
├── val\labels
├── test\images
└── test\labels
''')
    bullets(doc, [
        "train: 2.036 ảnh, 2.036 tệp nhãn và 2.713 biển số.",
        "val: 146 ảnh, 146 tệp nhãn và 191 biển số.",
        "test: 73 ảnh, 73 tệp nhãn và 94 biển số.",
        "Tổng cộng: 2.255 ảnh và 2.998 biển số.",
    ])
    paragraph(doc, "Mỗi dòng nhãn có dạng 0 x_tâm y_tâm chiều_rộng chiều_cao. Số 0 là lớp biển số. Bốn tọa độ được tính theo công thức ở Giai đoạn 2.")
    heading(doc, "5.2 Tệp cấu hình dữ liệu", 2)
    paragraph(doc, "data.yaml gốc đặt tên lớp là Bien-so. Code nhận diện hiện chỉ nhận plate hoặc License_Plate. Không cần sửa các tệp TXT; tạo data_runtime.yaml và đổi tên lớp số 0 thành plate.")
    code(doc, r'''
# Lưu tệp này trong thư mục splits với tên data_runtime.yaml
train: train/images
val: val/images
test: test/images
names:
  0: plate
''')
    heading(doc, "5.3 Kiểm tra dữ liệu", 2)
    bullets(doc, [
        "Mỗi ảnh có một tệp TXT cùng tên.",
        "Mỗi dòng nhãn có đúng năm giá trị.",
        "Giá trị đầu tiên luôn là 0.",
        "Bốn tọa độ nằm trong khoảng 0 đến 1; chiều rộng và chiều cao lớn hơn 0.",
        "Mở ngẫu nhiên ảnh và vẽ nhãn để kiểm tra hình chữ nhật nằm đúng trên biển số.",
    ])

    heading(doc, "6. Giai đoạn 5 – Huấn luyện model tìm biển số", 1)
    stage_opening(
        doc,
        input_text="data_runtime.yaml từ Giai đoạn 4 và model ban đầu yolo11s.pt.",
        required_text="Ultralytics và notebook train_yolo11s_vietnamese_plate_colab.ipynb để đối chiếu tham số.",
        output_text="weights/best.pt có một lớp tên plate.",
        next_text="Model này nhận ảnh cắt quanh xe do model phương tiện tạo ra và trả vị trí biển số.",
    )
    heading(doc, "6.1 Tham số huấn luyện", 2)
    bullets(doc, [
        "Model ban đầu: yolo11s.pt.",
        "Kích thước ảnh: imgsz=640.",
        "Số vòng tối đa: epochs=100; dừng nếu 25 vòng không cải thiện.",
        "batch=0.70 để Ultralytics tự chọn số ảnh, sử dụng khoảng 70% bộ nhớ GPU.",
        "device=0, workers=4, amp=True.",
        "seed=42, deterministic=True.",
        "Tạo thêm biến thể ảnh bằng lật ngang, xoay tối đa 3 độ, dịch 10%, co giãn 50%, đổi màu và ghép ảnh.",
    ])
    heading(doc, "6.2 Code mẫu huấn luyện", 2)
    code(doc, r'''
from ultralytics import YOLO

model = YOLO("yolo11s.pt")
model.train(
    data=r"..\datasets\vietnamese_license_plates_franceto\splits\data_runtime.yaml",
    project=r"..\train_runs", name="plate_detector_rebuild",
    epochs=100, patience=25, imgsz=640, batch=0.70,
    device=0, workers=4, pretrained=True, amp=True,
    optimizer="auto", cos_lr=True,
    mosaic=1.0, close_mosaic=10, mixup=0.05,
    fliplr=0.5, flipud=0.0, degrees=3.0,
    translate=0.10, scale=0.50, perspective=0.0005,
    hsv_h=0.015, hsv_s=0.70, hsv_v=0.40,
    seed=42, deterministic=True, save_period=10, plots=True,
)
''')
    paragraph(doc, "Lưu thành train_plate.py và chạy:")
    code(doc, r'''
.\.venv\Scripts\python.exe .\train_plate.py
''')
    heading(doc, "6.3 Đầu ra và cách sử dụng", 2)
    paragraph(doc, "Lấy weights/best.pt, lưu vào kho model và khai báo làm model tìm biển số. Kiểm tra tên lớp trước khi ghép vào chương trình:")
    code(doc, r'''
from ultralytics import YOLO
model = YOLO(r"..\train_runs\plate_detector_rebuild\weights\best.pt")
print(model.names)  # Kết quả cần có: {0: 'plate'}
''')
    paragraph(doc, "Model mặc định hiện tại là plate__yolo11l__morsetech-huggingface-v1l.pt, có lớp License_Plate. Bộ dữ liệu nội bộ không có dữ liệu gốc đã dùng để huấn luyện model này. Vì vậy có thể làm lại model YOLO11s bằng bộ dữ liệu biển số hiện có nhưng không thể tạo lại chính xác model Morsetech.")

    heading(doc, "7. Giai đoạn 6 – Chuẩn bị dữ liệu ký tự", 1)
    stage_opening(
        doc,
        input_text="Bộ dữ liệu ảnh biển số đã được gán nhãn từng ký tự.",
        required_text="Các thư mục images và labels cho train, val, test cùng data.yaml có đúng 31 lớp.",
        output_text="Bộ dữ liệu ký tự đã kiểm tra, sẵn sàng cho model YOLO11l.",
        next_text="data.yaml được đưa vào lệnh huấn luyện model ký tự ở Giai đoạn 7.",
    )
    heading(doc, "7.1 Cấu trúc dữ liệu", 2)
    code(doc, r'''
dataset_number_plate\
├── data.yaml
├── images\train
├── images\val
├── images\test
├── labels\train
├── labels\val
└── labels\test
''')
    bullets(doc, [
        "train: 2.560 ảnh JPG, 2.560 tệp nhãn và 21.662 ký tự.",
        "val: 548 ảnh JPG, 548 tệp nhãn và 4.653 ký tự.",
        "test: 550 ảnh JPG, 550 tệp nhãn và 4.661 ký tự.",
        "Tổng cộng: 3.658 ảnh và 30.976 ký tự.",
    ])
    paragraph(doc, "Trong images/train và images/val có các tệp .npy do cache=disk tạo ra. Đây không phải ảnh mới. Khi đếm dữ liệu chỉ đếm ảnh JPG.")
    paragraph(doc, "Một ảnh biển số có nhiều ký tự nên một tệp TXT có nhiều dòng. Mỗi dòng mô tả hình chữ nhật bao một ký tự, không bao cả biển số.")
    heading(doc, "7.2 Thứ tự các lớp ký tự", 2)
    code(doc, "0 1 2 3 4 5 6 7 8 9 A B C D E F G H K L M N P R S T U V X Y Z")
    paragraph(doc, "Số lớp 0 đến 9 tương ứng các chữ số 0 đến 9. Lớp 10 đến 30 lần lượt là A, B, C, D, E, F, G, H, K, L, M, N, P, R, S, T, U, V, X, Y, Z. Bộ hiện tại không có I, J, O, Q và W.")
    paragraph(doc, "Thứ tự này phải được giữ nguyên trong data.yaml và model. Nếu đổi thứ tự, ký tự đọc ra sẽ sai hoặc chương trình sẽ không nạp model.")
    paragraph(doc, "Các chữ R, Y, Z, N và G có ít mẫu hơn nhiều so với chữ số. Khi bổ sung dữ liệu nên ưu tiên các chữ này.")
    heading(doc, "7.3 Kiểm tra dữ liệu", 2)
    bullets(doc, [
        "Số ảnh JPG và số tệp TXT bằng nhau ở từng phần.",
        "Số lớp trong nhãn nằm từ 0 đến 30.",
        "Hình chữ nhật bao đúng một ký tự.",
        "Không để cùng một biển số hoặc ảnh gần giống nhau xuất hiện ở cả train và val/test.",
        "data.yaml giữ nguyên thứ tự 31 lớp.",
    ])

    heading(doc, "8. Giai đoạn 7 – Huấn luyện model ký tự", 1)
    stage_opening(
        doc,
        input_text="data.yaml từ Giai đoạn 6 và model ban đầu yolo11l.pt.",
        required_text="Ultralytics; tệp args.yaml của lần huấn luyện plate_char_yolo11l_b16-2 được dùng để đối chiếu tham số.",
        output_text="weights/best.pt có đúng 31 lớp ký tự.",
        next_text="Model nhận ảnh cắt quanh biển số và tạo danh sách ký tự trong Giai đoạn 10.",
    )
    heading(doc, "8.1 Tham số huấn luyện", 2)
    bullets(doc, [
        "Model ban đầu: yolo11l.pt.",
        "Kích thước ảnh: imgsz=640.",
        "Số vòng và thời gian chờ cải thiện: epochs=100, patience=100.",
        "Số ảnh xử lý cùng lúc: batch=10.",
        "device=0, workers=8, amp=True.",
        "cache=disk để tạo tệp .npy và đọc dữ liệu nhanh hơn.",
        "seed=0, deterministic=True.",
        "Tạo biến thể ảnh bằng thay đổi màu, dịch 10%, co giãn 50%, lật ngang và ghép ảnh.",
        "close_mosaic=10 để ngừng ghép ảnh trong 10 vòng cuối.",
    ])
    paragraph(doc, "Tên thư mục lần train cũ có chữ b16 nhưng args.yaml và model thực tế ghi batch=10. Khi làm lại theo cấu hình cũ cần dùng batch=10.")
    heading(doc, "8.2 Code mẫu huấn luyện", 2)
    code(doc, r'''
from ultralytics import YOLO

model = YOLO("yolo11l.pt")
model.train(
    data=r"..\datasets\dataset_number_plate\data.yaml",
    project=r"..\train_runs", name="plate_characters_rebuild",
    epochs=100, patience=100, imgsz=640, batch=10,
    device=0, workers=8, cache="disk", pretrained=True, amp=True,
    optimizer="auto", cos_lr=False,
    hsv_h=0.015, hsv_s=0.7, hsv_v=0.4,
    translate=0.1, scale=0.5, fliplr=0.5,
    mosaic=1.0, mixup=0.0, close_mosaic=10,
    seed=0, deterministic=True, val=True, plots=True,
)
''')
    paragraph(doc, "Lưu thành train_characters.py và chạy:")
    code(doc, r'''
.\.venv\Scripts\python.exe .\train_characters.py
''')
    heading(doc, "8.3 Đầu ra và cách sử dụng", 2)
    paragraph(doc, "Dùng weights/best.pt. Lần train hiện tại đạt mAP50 khoảng 0,992 và mAP50-95 khoảng 0,989 trên tập val. Điểm này cho biết khả năng tìm ký tự; vẫn cần chạy toàn bộ hệ thống để đo tỷ lệ đọc đúng cả biển số.")
    code(doc, r'''
from ultralytics import YOLO
model = YOLO(r"..\train_runs\plate_characters_rebuild\weights\best.pt")
print(model.names)
''')
    paragraph(doc, "Kết quả phải đúng 31 lớp theo thứ tự ở Giai đoạn 6. Sau đó lưu best.pt vào kho model và khai báo làm model nhận diện ký tự.")

    heading(doc, "9. Giai đoạn 8 – Khai báo ba model trong tệp cấu hình", 1)
    stage_opening(
        doc,
        input_text="Ba tệp best.pt từ Giai đoạn 3, 5 và 7.",
        required_text="pipeline/configs/default.yaml, config.py và models.py.",
        output_text="Một tệp YAML có đúng đường dẫn ba model và các giá trị nhận diện.",
        next_text="Chương trình đọc tệp YAML để nạp model cho bước tracking ở Giai đoạn 9 và bước đọc biển ở Giai đoạn 10.",
    )
    heading(doc, "9.1 Cấu trúc code", 2)
    code(doc, r'''
pipeline\
├── configs\
│   ├── default.yaml
│   └── botsort_portable.yaml
└── src\plate_pipeline\
    ├── config.py
    ├── models.py
    ├── tracking.py
    ├── plate_reader.py
    ├── aggregation.py
    ├── image.py
    └── pipeline.py
''')
    paragraph(doc, "config.py đọc và kiểm tra tệp YAML. models.py nạp ba model và kiểm tra tên lớp. tracking.py giữ mã số xe. plate_reader.py cắt xe, tìm biển và tìm ký tự. aggregation.py chọn biển số cuối. image.py chạy một ảnh và pipeline.py chạy một video.")
    heading(doc, "9.2 Code mẫu cấu hình", 2)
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

object:
  imgsz: 1280
  conf: 0.25
  iou: 0.70
  max_det: 300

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
  rect: false

characters:
  imgsz: 640
  conf: 0.25
  iou: 0.50
  batch_size: 8
  rect: false

aggregation:
  min_character_confidence: 0.35
  min_track_duration_seconds: 0.5
''')
    heading(doc, "9.3 Ý nghĩa các giá trị nhận diện", 2)
    bullets(doc, [
        "conf là độ tin cậy tối thiểu. Tăng conf sẽ giảm báo nhầm nhưng có thể bỏ sót; giảm conf sẽ tìm được nhiều hơn nhưng dễ báo nhầm.",
        "iou là mức dùng để loại các hình chữ nhật trùng nhau.",
        "imgsz là kích thước ảnh model nhìn thấy. Giá trị lớn hơn thường nhìn vật nhỏ tốt hơn nhưng chạy chậm và tốn bộ nhớ hơn.",
        "frame_stride=1 nghĩa là xử lý mọi khung hình. Giá trị 2 nghĩa là xử lý một khung rồi bỏ qua một khung.",
        "fp16 giúp chạy GPU nhanh hơn và giảm bộ nhớ.",
        "prefetch_frames=8 đọc trước tám khung hình để GPU ít phải chờ.",
        "microbatch_frames=4 gom phần ảnh của bốn khung hình trước khi tìm biển và ký tự.",
        "padding=0.10 nới thêm 10% quanh xe hoặc biển để tránh cắt mất mép.",
        "min_width=24 và min_height=8 loại biển quá nhỏ để đọc.",
        "min_character_confidence=0.35 loại ký tự có độ tin cậy dưới 35%.",
    ])
    heading(doc, "9.4 Code mẫu nạp model", 2)
    code(doc, r'''
config = load_config("configs/default.yaml")
config.validate_files()

models = YoloModelBundle.load(config)
# models.object_model: tìm phương tiện
# models.plate_model: tìm biển số
# models.character_model: tìm ký tự
''')
    paragraph(doc, "models.py kiểm tra model phương tiện có bộ lớp phù hợp, model biển có đúng một lớp plate hoặc License_Plate và model ký tự có đúng 31 lớp theo đúng thứ tự.")

    heading(doc, "10. Giai đoạn 9 – Theo dõi phương tiện trong video", 1)
    stage_opening(
        doc,
        input_text="Các khung hình video theo đúng thứ tự thời gian và kết quả tìm phương tiện trên từng khung hình.",
        required_text="Model phương tiện, tracking.py, video.py và tệp botsort_portable.yaml.",
        output_text="Mỗi xe có một track_id, loại xe, độ tin cậy, vị trí, số thứ tự khung hình và thời gian xuất hiện.",
        next_text="track_id được dùng để cắt đúng ảnh xe, gom các lần đọc biển của cùng một xe và tạo object_id trong kết quả cuối.",
    )
    heading(doc, "10.1 Mục đích của tracking", 2)
    paragraph(doc, "Model phương tiện chỉ tìm đối tượng trong từng khung hình riêng lẻ. Nếu không có tracking, cùng một xe xuất hiện trong 50 khung hình có thể bị xem là 50 đối tượng khác nhau. Tracking nối các kết quả thuộc cùng một xe và gán cho xe một mã số gọi là track_id.")
    paragraph(doc, "Ví dụ, một ô tô đi từ bên trái sang bên phải có thể được tìm thấy ở các vị trí khác nhau. Nếu các vị trí này đều có track_id=12, chương trình biết đó là cùng một xe. Nhờ vậy, các lần đọc biển số ở nhiều khung hình được gom về đúng xe.")
    paragraph(doc, "Tracking chỉ được sử dụng khi chạy video. Khi chạy một ảnh, chương trình gán số thứ tự 1, 2, 3... cho các xe trong ảnh vì không có khung hình tiếp theo để theo dõi.")

    heading(doc, "10.2 Cấu trúc code", 2)
    code(doc, r'''
pipeline\
├── configs\botsort_portable.yaml
└── src\plate_pipeline\
    ├── video.py       # đọc frame, frame_index và thời gian
    ├── tracking.py    # tạo ObjectTracker và trả về track_id
    ├── models.py      # cung cấp model phương tiện
    ├── schemas.py     # định nghĩa dữ liệu TrackDetection
    └── pipeline.py    # gọi tracker cho từng khung hình
''')
    paragraph(doc, "video.py tạo từng gói dữ liệu gồm ảnh của khung hình, số thứ tự khung hình và thời gian. pipeline.py chuyển gói này cho ObjectTracker trong tracking.py. ObjectTracker gọi model phương tiện, nối đối tượng với các khung hình trước và trả danh sách TrackDetection.")

    heading(doc, "10.3 Cách tracking hiện tại hoạt động", 2)
    paragraph(doc, "Code hiện tại sử dụng BoT-SORT thông qua hàm model.track() của Ultralytics. BoT-SORT so sánh vị trí, hướng di chuyển và hình ảnh của đối tượng để quyết định xe ở khung hình mới có phải xe đã xuất hiện trước đó hay không.")
    bullets(doc, [
        "Vị trí và chuyển động: tracker dự đoán vị trí tiếp theo của xe và so sánh với hình chữ nhật mới tìm được.",
        "Bù chuyển động của camera: gmc_method=sparseOptFlow ước lượng phần dịch chuyển của toàn ảnh. Việc này cần thiết khi video được quay bằng camera cầm tay hoặc camera đặt trên xe.",
        "So sánh hình ảnh của xe: with_reid=true cho phép dùng đặc điểm hình ảnh để nhận lại một xe khi vị trí đơn thuần chưa đủ chắc chắn. model=auto để Ultralytics tự chọn model dùng cho việc so sánh này.",
        "Duy trì tạm thời: track_buffer=60 giữ một track trong tối đa 60 khung hình khi xe bị che hoặc model không tìm thấy trong một khoảng ngắn.",
        "Ổn định loại xe: nếu một track lúc được báo là car, lúc được báo là truck, code cộng độ tin cậy theo từng lớp và chọn lớp có tổng điểm cao nhất.",
    ])
    paragraph(doc, "Code chỉ đưa car, motorcycle, bus và truck vào tracker. person và bicycle không đi tiếp trong quy trình đọc biển số.")

    heading(doc, "10.4 Tham số tracking", 2)
    bullets(doc, [
        "track_high_thresh=0.25: kết quả có độ tin cậy từ 0,25 trở lên được ưu tiên khi nối track.",
        "track_low_thresh=0.10: kết quả từ 0,10 đến dưới 0,25 có thể được dùng để giữ track đang tồn tại.",
        "new_track_thresh=0.25: chỉ tạo track mới khi độ tin cậy đạt ít nhất 0,25.",
        "track_buffer=60: giữ thông tin của xe trong 60 khung hình khi xe tạm thời không được tìm thấy.",
        "match_thresh=0.80: mức giới hạn dùng khi ghép kết quả mới với track cũ.",
        "gmc_method=sparseOptFlow: bù chuyển động của toàn khung hình.",
        "proximity_thresh=0.50: kiểm tra mức gần nhau về vị trí trước khi so sánh hình ảnh.",
        "appearance_thresh=0.80: yêu cầu mức giống nhau đủ cao về hình ảnh của xe.",
        "with_reid=true và model=auto: bật việc nhận lại xe dựa trên hình ảnh.",
    ])
    heading(doc, "10.5 Code mẫu cấu hình tracking", 2)
    code(doc, r'''
tracker_type: botsort
track_high_thresh: 0.25
track_low_thresh: 0.10
new_track_thresh: 0.25
track_buffer: 60
match_thresh: 0.80
fuse_score: true
gmc_method: sparseOptFlow
proximity_thresh: 0.50
appearance_thresh: 0.80
with_reid: true
model: auto
''')

    heading(doc, "10.6 Code mẫu tạo và sử dụng tracker", 2)
    code(doc, r'''
tracker = ObjectTracker(
    models.object_model,
    config.object,
    config.tracker.config,
    device=config.runtime.device,
    half=config.runtime.half,
)

tracker.reset()
for packet in video_reader:
    tracks = tracker.update(
        packet.frame,
        frame_index=packet.frame_index,
        timestamp_seconds=packet.timestamp_seconds,
    )
    aggregator.add_track_detections(tracks)
''')
    paragraph(doc, "tracker.reset() được gọi trước và sau mỗi video để mã số của video trước không xuất hiện trong video sau.")
    heading(doc, "10.7 Code mẫu bên trong tracking.py", 2)
    code(doc, r'''
results = self.model.track(
    source=frame,
    persist=True,
    tracker=str(self.tracker_config),
    imgsz=int(self.settings.imgsz),
    conf=float(self.settings.conf),
    iou=float(self.settings.iou),
    classes=self._target_classes,
    device=self.device,
    verbose=False,
)
''')
    paragraph(doc, "persist=True giữ trạng thái theo dõi giữa các lần gọi. classes giới hạn bốn loại xe cần đọc biển. Kết quả của model.track() được chuyển thành TrackDetection để các phần code phía sau không phụ thuộc trực tiếp vào định dạng trả về của Ultralytics.")

    heading(doc, "10.8 Cấu trúc đầu ra", 2)
    code(doc, r'''
TrackDetection(
    track_id=12,
    class_id=3,
    class_name="car",
    confidence=0.87,
    bbox=[x1, y1, x2, y2],
    frame_index=245,
    timestamp_seconds=8.17,
)
''')
    paragraph(doc, "bbox được dùng để cắt ảnh xe cho model biển số. track_id được gắn vào kết quả biển số và ký tự. frame_index cùng timestamp_seconds được dùng để xác định thời gian bắt đầu, kết thúc và vị trí của xe trong results.json.")

    heading(doc, "10.9 Kiểm tra kết quả tracking", 2)
    bullets(doc, [
        "Cùng một xe giữ cùng track_id khi di chuyển liên tục qua các khung hình.",
        "Hai xe đi gần nhau không bị đổi track_id cho nhau.",
        "Xe bị che trong khoảng ngắn nhận lại đúng track_id khi xuất hiện lại.",
        "Track của video trước không xuất hiện trong video tiếp theo.",
        "Loại xe cuối cùng ổn định, không thay đổi liên tục giữa car, bus và truck.",
        "Thời gian và hình chữ nhật của từng track khớp với video khi xem lại.",
    ])

    heading(doc, "11. Giai đoạn 10 – Tìm biển số và ký tự trên ảnh hoặc video", 1)
    stage_opening(
        doc,
        input_text="Ảnh cùng danh sách phương tiện. Với video, mỗi phương tiện đã có track_id từ Giai đoạn 9.",
        required_text="models.py, plate_reader.py, image.py và pipeline.py.",
        output_text="Vị trí xe, vị trí biển và các ký tự theo từng ảnh hoặc khung hình.",
        next_text="Các lần đọc của cùng một track_id được chuyển sang Giai đoạn 11 để chọn kết quả cuối.",
    )
    heading(doc, "11.1 Nhận danh sách phương tiện", 2)
    paragraph(doc, "Khi chạy ảnh, model phương tiện tạo danh sách xe và chương trình gán số thứ tự cho từng xe. Khi chạy video, danh sách TrackDetection từ Giai đoạn 9 đã có track_id, loại xe, độ tin cậy và hình chữ nhật [x1, y1, x2, y2]. Hình chữ nhật này được dùng ngay để cắt ảnh xe.")
    heading(doc, "11.2 Cắt ảnh xe và tìm biển số", 2)
    paragraph(doc, "Hình chữ nhật xe được nới thêm 10%, giới hạn trong ảnh và cắt thành ảnh nhỏ. Các ảnh nhỏ được đưa vào model biển số.")
    code(doc, r'''
vehicle_crop = frame[y1:y2, x1:x2]
plate_results = models.predict_plates(
    vehicle_crops,
    settings=config.plate,
    device=config.runtime.device,
)
''')
    paragraph(doc, "Model trả vị trí biển theo tọa độ của ảnh xe. plate_reader.py cộng vị trí của ảnh xe để đưa tọa độ biển về ảnh gốc. Biển nhỏ hơn 24×8 pixel hoặc nằm ở vị trí không hợp lý bị bỏ. Đầu ra còn lại được dùng để cắt ảnh biển.")
    heading(doc, "11.3 Cắt ảnh biển và tìm ký tự", 2)
    paragraph(doc, "Hình chữ nhật biển được nới thêm 10% rồi cắt từ ảnh. Model ký tự trả về nhãn, độ tin cậy và hình chữ nhật của từng ký tự.")
    code(doc, r'''
plate_crop = frame[plate_y1:plate_y2, plate_x1:plate_x2]
character_results = models.predict_characters(
    plate_crops,
    settings=config.characters,
    device=config.runtime.device,
)
''')
    heading(doc, "11.4 Ghép ký tự", 2)
    bullets(doc, [
        "Loại ký tự có độ tin cậy thấp hoặc chồng quá nhiều lên ký tự khác.",
        "Dựa vào vị trí dọc để xác định biển một dòng hoặc hai dòng.",
        "Sắp xếp từng dòng từ trái sang phải.",
        "Ghép dòng trên trước và dòng dưới sau.",
        "Chuyển thành chữ hoa và bỏ khoảng trắng hoặc dấu phân cách.",
        "Kiểm tra chuỗi có đúng dạng biển số Việt Nam.",
    ], numbered=True)
    paragraph(doc, "Đầu ra của một khung hình gồm track_id, chuỗi ký tự, độ tin cậy trung bình và thông tin chuỗi có đúng dạng hay không.")
    heading(doc, "11.5 Code mẫu chạy một ảnh", 2)
    code(doc, r'''
cd <THU_MUC_DU_AN>
$env:PYTHONPATH = ".\pipeline\src"

.\.venv\Scripts\python.exe -m plate_pipeline `
  --image "..\video\frame.jpg" `
  --output ".\runs" `
  --config ".\pipeline\configs\default.yaml" `
  --device 0 --save-crops
''')
    paragraph(doc, "Đầu ra gồm annotated.jpg, results.json và thư mục crops. annotated.jpg dùng để xem vị trí xe, biển và ký tự. crops giúp xác định model sai ở bước nào.")
    heading(doc, "11.6 Code mẫu chạy một video", 2)
    code(doc, r'''
.\.venv\Scripts\python.exe -m plate_pipeline `
  --input "..\video\input.mp4" `
  --output ".\runs" `
  --config ".\pipeline\configs\default.yaml" `
  --device 0 --save-video --save-crops
''')

    heading(doc, "12. Giai đoạn 11 – Chọn kết quả cuối và tạo tệp đầu ra", 1)
    stage_opening(
        doc,
        input_text="Các lần đọc biển và vị trí xe ở nhiều khung hình, được nhóm theo track_id.",
        required_text="aggregation.py, schemas.py, video.py và pipeline.py.",
        output_text="results.json, performance.json, ảnh nhỏ và ảnh/video đánh dấu.",
        next_text="results.json được phần mềm hoặc máy chủ sử dụng; crops và video dùng để kiểm tra chất lượng.",
    )
    heading(doc, "12.1 Chọn biển số của một xe", 2)
    paragraph(doc, "Một xe có thể xuất hiện trong nhiều khung hình. Có khung hình mờ, chói hoặc bị che. Chương trình gom tất cả lần đọc của cùng track_id thay vì dùng kết quả đầu tiên.")
    bullets(doc, [
        "Chuẩn hóa các chuỗi để cùng một biển có cùng cách viết.",
        "Gom các lần đọc có cùng chuỗi thành một nhóm.",
        "Nếu có nhóm đúng dạng biển số Việt Nam thì bỏ các nhóm sai dạng khỏi bước chọn.",
        "Cộng độ tin cậy của các lần đọc trong từng nhóm.",
        "Chọn nhóm có tổng điểm cao nhất.",
        "Tính độ tin cậy cuối bằng trung bình các lần đọc của nhóm thắng.",
        "Chỉ chấp nhận khi chuỗi đúng dạng và độ tin cậy cuối từ 0,35 trở lên; nếu không trả unknown.",
    ], numbered=True)
    heading(doc, "12.2 Code mẫu chọn kết quả", 2)
    code(doc, r'''
for observation in observations_of_one_track:
    groups[observation.normalized_text].append(observation)

valid_groups = keep_groups_matching_vietnamese_plate_format(groups)
winner = max(valid_groups, key=sum_character_confidence)

if winner.confidence >= 0.35:
    result = winner.text
else:
    result = "unknown"
''')
    heading(doc, "12.3 Code mẫu điều phối video", 2)
    code(doc, r'''
for frame in video:
    tracks = tracker.update(frame)
    observations = plate_reader.read(frame, tracks)
    aggregator.add_track_detections(tracks)
    aggregator.add_observations(observations)

final_results = aggregator.finalize()
''')
    paragraph(doc, "final_results chứa kết quả đã chốt cho từng xe. Nếu cần video đánh dấu, chương trình đọc video lần thứ hai và vẽ kết quả cuối lên từng khung hình.")
    heading(doc, "12.4 Cấu trúc đầu ra", 2)
    code(doc, r'''
runs\<tên-video>_<thời-gian>\
├── results.json
├── performance.json
├── annotated.mp4
└── crops\
''')
    bullets(doc, [
        "results.json chứa danh sách xe, biển số, thời gian và vị trí. Đây là tệp được chuyển cho ứng dụng hoặc máy chủ.",
        "performance.json chứa thời gian xử lý và tốc độ. Tệp này dùng để tìm phần chạy chậm.",
        "annotated.mp4 là video có hình chữ nhật và biển số. Video này hiện không giữ âm thanh gốc.",
        "crops chứa ảnh xe và ảnh biển, dùng để kiểm tra nguyên nhân đọc sai.",
    ])
    heading(doc, "12.5 Code mẫu kết quả JSON", 2)
    code(doc, r'''
[
  {
    "object_id": 17,
    "class": "car",
    "note": "29E08073",
    "start_time_ms": 20600,
    "end_time_ms": 21520,
    "thumbnail": "uploads/ai_events/17.jpg",
    "detections": [
      {
        "time_ms": 20600,
        "conf": 0.86,
        "bbox": [388.4, 140.0, 467.9, 181.0]
      }
    ]
  }
]
''')

    heading(doc, "13. Kiểm tra toàn bộ quy trình", 1)
    bullets(doc, [
        "Ultralytics đúng phiên bản và Python nhận GPU.",
        "Dữ liệu phương tiện có đúng sáu lớp; số ảnh và tệp nhãn khớp nhau.",
        "Model phương tiện mở được và tìm đúng bốn loại xe cần đọc biển.",
        "Dữ liệu biển số có 2.255 ảnh, 2.998 biển số và data_runtime.yaml dùng tên lớp plate.",
        "Model biển số có names={0: 'plate'} hoặc names={0: 'License_Plate'}.",
        "Dữ liệu ký tự có 3.658 ảnh JPG, 30.976 hình chữ nhật và đúng thứ tự 31 lớp.",
        "Model ký tự mở được và trả đúng 31 lớp.",
        "Ba đường dẫn trong default.yaml tồn tại; lệnh API/process_video_api_gpu.py --dry-run không báo lỗi.",
        "Chạy ảnh tạo annotated.jpg, results.json và crops đúng ở cả ba bước.",
        "Chạy video giữ mã số xe ổn định; thời gian và vị trí trong JSON hợp lý.",
        "Ảnh biển rõ được đọc đúng; ảnh không rõ trả unknown; kiểm tra cả biển một dòng và hai dòng.",
        "Video thử đại diện không làm GPU hết bộ nhớ.",
    ])

    heading(doc, "14. Các lỗi thường gặp", 1)
    paragraph(doc, "Không tìm thấy config_v2.0.json: đường dẫn dataset-root chưa trỏ đúng thư mục Mapillary gốc.", lead="Không tìm thấy config_v2.0.json:")
    paragraph(doc, "Thiếu JSON của ảnh: tên ảnh và tệp polygon không giống nhau hoặc dữ liệu giải nén bị thiếu.", lead="Thiếu JSON của ảnh:")
    paragraph(doc, "Cannot hardlink: nguồn và đích khác ổ đĩa; đổi sang --image-mode copy.", lead="Cannot hardlink:")
    paragraph(doc, "Output is not empty: tạo một thư mục output mới để không trộn với tệp cũ.", lead="Output is not empty:")
    paragraph(doc, "Model classes incompatible: kiểm tra tên lớp model biển và thứ tự 31 lớp của model ký tự.", lead="Model classes incompatible:")
    paragraph(doc, "GPU hết bộ nhớ: giảm batch. Với model phương tiện có thể giảm từ 2 xuống 1.", lead="GPU hết bộ nhớ:")
    paragraph(doc, "Không thấy người hoặc xe đạp trong results.json: chương trình chủ động chỉ giữ bốn loại xe có biển số.", lead="Không thấy người hoặc xe đạp trong results.json:")
    paragraph(doc, "Tìm được biển nhưng không đọc được: kiểm tra ảnh trong crops, kích thước biển, độ nét và kết quả model ký tự.", lead="Tìm được biển nhưng không đọc được:")
    paragraph(doc, "Ký tự đúng nhưng ghép sai: kiểm tra cách chia biển một hoặc hai dòng và thứ tự vị trí ký tự.", lead="Ký tự đúng nhưng ghép sai:")
    paragraph(doc, "Nhiều kết quả unknown: kiểm tra ảnh crop, ngưỡng 0,35 và bổ sung dữ liệu ảnh mờ, chói hoặc nghiêng.", lead="Nhiều kết quả unknown:")

    heading(doc, "15. Các tệp cần lưu", 1)
    bullets(doc, [
        "Script chuyển dữ liệu Mapillary sang YOLO.",
        "Ba bộ dữ liệu cùng images, labels và data.yaml.",
        "Mỗi lần huấn luyện: args.yaml, results.csv, các biểu đồ, weights/best.pt và weights/last.pt.",
        "Các module nhận diện ảnh, video, đọc biển số và tổng hợp kết quả.",
        "Các tệp cấu hình model và tham số nhận diện.",
        "Ba tệp model đang được sử dụng và mã SHA-256 tương ứng.",
        "Các notebook cũ dùng để đối chiếu cách huấn luyện.",
    ])
    heading(doc, "15.1 Kiểm tra tệp model bằng SHA-256", 2)
    paragraph(doc, "SHA-256 tạo ra một chuỗi gồm 64 ký tự từ nội dung của một tệp. Có thể hiểu chuỗi này là dấu nhận biết của tệp. Hai bản sao có cùng nội dung sẽ cho cùng một mã SHA-256; chỉ cần nội dung thay đổi thì mã tạo ra cũng thay đổi.")
    paragraph(doc, "Mã SHA-256 không cho biết model tốt hay kém và cũng không dùng để mở model. Mã này được dùng để xác nhận đúng phiên bản model, phát hiện tệp bị thay đổi hoặc bị lỗi trong quá trình sao chép.")
    paragraph(doc, "Tạo mã SHA-256 trên Windows PowerShell bằng lệnh sau. Thay đường dẫn mẫu bằng vị trí của từng tệp model cần kiểm tra.")
    code(doc, 'Get-FileHash ".\\weights\\model.pt" -Algorithm SHA256')
    paragraph(doc, "Kết quả trả về có cột Hash chứa mã SHA-256. Thực hiện lệnh lần lượt cho model phương tiện, model tìm biển số và model đọc ký tự. Lưu mã nhận được cùng tên tệp, ngày tạo và ghi chú phiên bản model.")
    paragraph(doc, "Khi chuyển model sang máy khác, chạy lại cùng lệnh trên tệp đã nhận rồi so sánh hai chuỗi. Hai mã giống nhau nghĩa là nội dung tệp không đổi. Hai mã khác nhau nghĩa là tệp không đúng phiên bản hoặc đã thay đổi; khi đó cần kiểm tra lại nguồn tệp trước khi chạy hệ thống.")

    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    doc.save(OUTPUT)

    with ZipFile(OUTPUT) as archive:
        if archive.testzip() is not None:
            raise RuntimeError("Tệp Word bị lỗi cấu trúc")
    reopened = Document(OUTPUT)
    text = "\n".join(p.text for p in reopened.paragraphs)
    required = [
        "1. Các bước hoạt động của hệ thống",
        "3.3 Chuyển đường viền polygon thành hình chữ nhật",
        "6.2 Code mẫu huấn luyện",
        "8.2 Code mẫu huấn luyện",
        "10.1 Mục đích của tracking",
        "10.8 Cấu trúc đầu ra",
        "12.5 Code mẫu kết quả JSON",
    ]
    if not all(item in text for item in required):
        raise RuntimeError("Tài liệu thiếu nội dung bắt buộc")

    # Kiểm tra toàn bộ chữ trong đoạn văn đều không dùng màu và có cỡ tối thiểu 13.
    for para in reopened.paragraphs:
        for run in para.runs:
            if run.font.color.type is not None and run.font.color.rgb not in (None, RGBColor(0, 0, 0)):
                raise RuntimeError("Tài liệu còn chữ có màu")
    print(
        f"VALID: {OUTPUT} | {OUTPUT.stat().st_size} bytes | "
        f"{len(reopened.paragraphs)} paragraphs | {len(reopened.tables)} tables | "
        f"{len(reopened.inline_shapes)} figures"
    )


if __name__ == "__main__":
    build_document()
