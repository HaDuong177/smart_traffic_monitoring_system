from __future__ import annotations

from pathlib import Path
from zipfile import ZipFile

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Inches, Pt, RGBColor

from generate_technical_document import (
    AMBER,
    BLUE,
    GREEN,
    LIGHT_BLUE,
    NAVY,
    RED,
    OUTPUT,
    add_bullets,
    add_caption,
    add_code,
    add_field,
    add_heading,
    add_note,
    add_numbered,
    add_para,
    add_table,
    configure_page,
    configure_styles,
    create_charts,
    set_cell_shading,
)


def build_document() -> None:
    class_chart, result_chart = create_charts()
    doc = Document()
    configure_styles(doc)
    configure_page(doc)
    doc.core_properties.title = "Hướng dẫn làm lại hệ thống nhận diện phương tiện và biển số"
    doc.core_properties.subject = "Chuẩn bị dữ liệu, huấn luyện ba model và chạy nhận diện"
    doc.core_properties.author = "Project YOLO Detector Plate"

    # Trang bìa
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_before = Pt(70)
    r = p.add_run("HƯỚNG DẪN THỰC HIỆN")
    r.bold = True
    r.font.size = Pt(18)
    r.font.color.rgb = RGBColor.from_string(BLUE)
    p = doc.add_paragraph(style="Title")
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.add_run("LÀM LẠI HỆ THỐNG\nNHẬN DIỆN PHƯƠNG TIỆN VÀ BIỂN SỐ")
    p = doc.add_paragraph(style="Subtitle")
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.add_run("Từ dữ liệu ban đầu đến model hoàn chỉnh và chương trình chạy nhận diện")
    bar = doc.add_table(rows=1, cols=1)
    set_cell_shading(bar.cell(0, 0), BLUE)
    doc.add_paragraph()
    add_table(doc, ["Nội dung", "Thông tin"], [
        ["Mục đích", "Giúp người đọc có thể chuẩn bị dữ liệu, huấn luyện lại ba model và chạy thử hệ thống."],
        ["Ba model", "Nhận diện phương tiện; tìm biển số; nhận diện từng ký tự trên biển số."],
        ["Phạm vi kiểm tra", r"tools, data\datasets, notebooks, runs\train và workspace project."],
        ["Ngày cập nhật", "04/09/2026"],
        ["Môi trường đã chạy", "Windows, Python 3.11, GPU NVIDIA RTX 3060 Ti 8 GB"],
    ])
    doc.add_paragraph()
    p = doc.add_paragraph("Tài liệu dùng các tệp và kết quả đang có trên máy làm căn cứ.")
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.runs[0].italic = True
    doc.add_page_break()

    add_heading(doc, "Mục lục", 1)
    p = doc.add_paragraph()
    add_field(p, 'TOC \\o "1-3" \\h \\z \\u')
    add_note(doc, "Khi mở bằng Word", "Nhấn Ctrl+A, sau đó nhấn F9 và chọn cập nhật toàn bộ để hiện đúng mục lục và số trang.", LIGHT_BLUE)
    doc.add_page_break()

    add_heading(doc, "1. Đọc nhanh trước khi bắt đầu", 1)
    add_para(doc, "Hệ thống không dùng một model duy nhất. Nó dùng ba model nối tiếp nhau. Model đầu tìm xe, model thứ hai tìm biển số trong phần ảnh của xe, model thứ ba tìm từng ký tự trong phần ảnh biển số.")
    add_table(doc, ["Thứ tự", "Model làm gì?", "Dữ liệu đưa vào", "Kết quả"], [
        ["1", "Nhận diện phương tiện", "Ảnh đường phố hoặc từng khung hình video", "Vị trí ô tô, xe máy, xe buýt, xe tải"],
        ["2", "Tìm biển số", "Phần ảnh đã cắt quanh từng xe", "Vị trí biển số"],
        ["3", "Nhận diện ký tự", "Phần ảnh đã cắt quanh biển số", "Các số và chữ trên biển"],
        ["4", "Ghép kết quả", "Các ký tự và các lần nhìn thấy cùng một xe", "Chuỗi biển số cuối cùng hoặc unknown"],
    ])
    add_heading(doc, "1.1 Kết quả cần có sau khi làm xong", 2)
    add_bullets(doc, [
        r"Model phương tiện: weights\object\pt\object__yolo26l__mapillary6_1280p.pt",
        r"Model tìm biển số: weights\plate\pt\plate__yolo11l__morsetech-huggingface-v1l.pt hoặc model tự huấn luyện.",
        r"Model ký tự: weights\character\pt\character__yolo11l__plate_char_b16.pt",
        "Một tệp cấu hình chỉ đúng đường dẫn của ba model.",
        "Chạy được một ảnh và một video; nhận được results.json cùng ảnh/video đã đánh dấu.",
    ])
    add_heading(doc, "1.2 Thứ tự thực hiện", 2)
    add_numbered(doc, [
        "Cài môi trường chạy.",
        "Chuẩn bị dữ liệu và huấn luyện model phương tiện.",
        "Chuẩn bị dữ liệu và huấn luyện model tìm biển số.",
        "Chuẩn bị dữ liệu và huấn luyện model ký tự.",
        "Đưa ba model vào tệp cấu hình.",
        "Chạy thử trên ảnh, sau đó chạy thử trên video.",
        "Đối chiếu kết quả theo danh sách kiểm tra ở cuối tài liệu.",
    ])

    add_heading(doc, "2. Các thư mục và tệp đã có", 1)
    add_table(doc, ["Vị trí", "Nội dung"], [
        [r"tools\dataset\convert_mapillary_to_yolo_no_group.py", "Chuyển dữ liệu Mapillary sang định dạng dùng để huấn luyện model phương tiện."],
        [r"data\datasets\mapillary_yolo_human_vehicles_yolo_v2", "Dữ liệu phương tiện đã chuyển đổi."],
        [r"data\datasets\vietnamese_license_plates_franceto", "Dữ liệu tìm vị trí biển số."],
        [r"data\datasets\dataset_number_plate", "Dữ liệu từng ký tự trên biển số."],
        [r"notebooks\train_yolo11s_vietnamese_plate_colab.ipynb", "Notebook cũ để huấn luyện model tìm biển số trên Google Colab."],
        [r"runs\train", "Tham số, biểu đồ, kết quả và model từ các lần huấn luyện trước."],
        [r"weights", "Ba model đang được chương trình sử dụng."],
        [r"pipeline", "Mã chạy nhận diện ảnh và video."],
    ])
    add_note(doc, "Nguyên tắc", "Không ghi đè dữ liệu hoặc kết quả cũ. Mỗi lần chuyển dữ liệu và huấn luyện nên dùng một tên thư mục mới.", AMBER)

    add_heading(doc, "3. Cài môi trường", 1)
    add_heading(doc, "3.1 Cấu hình đã kiểm tra", 2)
    add_table(doc, ["Thành phần", "Phiên bản"], [
        ["Python", "3.11.9"],
        ["Ultralytics", "8.4.117"],
        ["PyTorch", "2.6.0, hỗ trợ CUDA 12.4"],
        ["OpenCV", "5.0.0"],
        ["GPU", "NVIDIA RTX 3060 Ti, bộ nhớ 8 GB"],
    ])
    add_heading(doc, "3.2 Lệnh cài đặt", 2)
    add_code(doc, r'''
cd .
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e ".\pipeline[dev]"
python -m pip install -r .\API\requirements_api.txt
''')
    add_para(doc, "Kiểm tra nhanh sau khi cài:")
    add_code(doc, r'''
.\.venv\Scripts\python.exe -c "import torch, ultralytics; print(ultralytics.__version__); print(torch.cuda.is_available())"
''')
    add_para(doc, "Kết quả mong đợi: phiên bản Ultralytics là 8.4.117 và dòng cuối là True. Nếu là False, chương trình chưa nhận GPU.")

    add_heading(doc, "4. Model 1 — Nhận diện phương tiện", 1)
    add_heading(doc, "4.1 Dữ liệu ban đầu", 2)
    add_para(doc, "Dữ liệu Mapillary lưu đường viền của đối tượng bằng nhiều điểm. Cách lưu này gọi là polygon. Trong khi đó YOLO cần một hình chữ nhật bao quanh đối tượng. Vì vậy phải chuyển đường viền thành hình chữ nhật trước khi huấn luyện.")
    add_code(doc, r'''
data\raw\mapillary\
├── config_v2.0.json
├── training\images\*.jpg
├── training\v2.0\polygons\*.json
├── validation\images\*.jpg
├── validation\v2.0\polygons\*.json
└── testing\images\*.jpg
''')
    add_para(doc, "Mỗi ảnh trong training và validation phải có một tệp JSON cùng tên. Phần testing chỉ có ảnh vì Mapillary không cung cấp nhãn kiểm tra công khai.")

    add_heading(doc, "4.2 Sáu loại đối tượng được giữ lại", 2)
    add_table(doc, ["Số lớp", "Tên lớp", "Nhãn Mapillary được đưa vào lớp này"], [
        ["0", "person", "Người đi bộ và người đang điều khiển xe đạp/xe máy"],
        ["1", "bicycle", "Xe đạp"],
        ["2", "bus", "Xe buýt"],
        ["3", "car", "Ô tô"],
        ["4", "motorcycle", "Xe máy"],
        ["5", "truck", "Xe tải"],
    ])
    add_note(doc, "Điểm cần nhớ", "Bản chuyển đổi đang dùng có tên no_group. Nhãn nhóm người person-group bị bỏ, không đưa vào lớp person. Các câu chú thích cũ trong mã nói có đưa nhóm người vào là không đúng với cách chương trình đang chạy.", RED)

    add_heading(doc, "4.3 Cách đổi đường viền thành hình chữ nhật", 2)
    add_para(doc, "Giả sử một đối tượng có nhiều điểm (x, y). Chương trình tìm bốn giá trị: điểm trái nhất, phải nhất, cao nhất và thấp nhất. Bốn giá trị này tạo thành hình chữ nhật nhỏ nhất bao hết đường viền.")
    add_code(doc, "x_trái = giá trị x nhỏ nhất       x_phải = giá trị x lớn nhất\ny_trên = giá trị y nhỏ nhất        y_dưới = giá trị y lớn nhất\n\nrộng = x_phải - x_trái             cao = y_dưới - y_trên\ntâm_x = (x_trái + x_phải) / 2      tâm_y = (y_trên + y_dưới) / 2")
    add_para(doc, "YOLO không lưu số pixel trực tiếp. YOLO chia các giá trị trên cho chiều rộng hoặc chiều cao của ảnh để đưa về khoảng từ 0 đến 1:")
    add_code(doc, "x_YOLO = tâm_x / chiều_rộng_ảnh\ny_YOLO = tâm_y / chiều_cao_ảnh\nw_YOLO = rộng / chiều_rộng_ảnh\nh_YOLO = cao / chiều_cao_ảnh\n\nDòng nhãn cuối cùng:\n<số_lớp> <x_YOLO> <y_YOLO> <w_YOLO> <h_YOLO>")
    add_heading(doc, "4.3.1 Ví dụ cụ thể", 3)
    add_para(doc, "Ảnh có kích thước 1.920 × 1.080 pixel. Đường viền của một ô tô có điểm trái nhất x=100, phải nhất x=500, trên cùng y=200 và dưới cùng y=600.")
    add_code(doc, "rộng = 500 - 100 = 400 pixel\ncao = 600 - 200 = 400 pixel\ntâm_x = (100 + 500) / 2 = 300\ntâm_y = (200 + 600) / 2 = 400\n\nx_YOLO = 300 / 1920 = 0,15625\ny_YOLO = 400 / 1080 = 0,37037\nw_YOLO = 400 / 1920 = 0,20833\nh_YOLO = 400 / 1080 = 0,37037")
    add_para(doc, "Ô tô là lớp số 3, vì vậy dòng được ghi vào tệp TXT là:")
    add_code(doc, "3 0.15625000 0.37037037 0.20833333 0.37037037")
    add_bullets(doc, [
        "Nếu một điểm nằm ngoài ảnh, chương trình kéo điểm đó về sát mép ảnh.",
        "Nếu hình chữ nhật nhỏ hơn 1 pixel theo chiều rộng hoặc chiều cao, chương trình bỏ đối tượng đó.",
        "Nếu ảnh không có đối tượng thuộc sáu lớp trên, chương trình vẫn tạo một tệp TXT rỗng. Đây là ảnh âm và vẫn có ích khi huấn luyện.",
    ])

    add_heading(doc, "4.4 Chạy chuyển đổi dữ liệu", 2)
    add_para(doc, "Bước 1 — chỉ kiểm tra, chưa ghi dữ liệu:")
    add_code(doc, r'''
.\.venv\Scripts\python.exe tools\dataset\convert_mapillary_to_yolo_no_group.py `
  --dataset-root data\raw\mapillary `
  --output-root data\datasets\mapillary_yolo_human_vehicles_yolo_v2
''')
    add_para(doc, "Bước 2 — chạy thử với 20 ảnh mỗi phần vào một thư mục mới:")
    add_code(doc, r'''
.\.venv\Scripts\python.exe tools\dataset\convert_mapillary_to_yolo_no_group.py `
  --dataset-root data\raw\mapillary `
  --output-root data\datasets\mapillary_smoke_test `
  --max-images-per-split 20 --image-mode hardlink --workers 8 --execute
''')
    add_para(doc, "Bước 3 — nếu chạy thử không lỗi, chuyển toàn bộ dữ liệu:")
    add_code(doc, r'''
.\.venv\Scripts\python.exe tools\dataset\convert_mapillary_to_yolo_no_group.py `
  --dataset-root data\raw\mapillary `
  --output-root data\datasets\mapillary_yolo_human_vehicles_yolo_v2_new `
  --image-mode hardlink --workers 8 --min-box-pixels 1 --execute
''')
    add_note(doc, "Nếu báo lỗi hardlink", "Đổi --image-mode hardlink thành --image-mode copy. Hardlink chỉ dùng thuận lợi khi dữ liệu nguồn và thư mục đích nằm trên cùng ổ đĩa.", AMBER)

    add_heading(doc, "4.5 Kết quả dữ liệu đúng", 2)
    add_code(doc, r'''
mapillary_yolo_human_vehicles_yolo_v2_new\
├── data.yaml
├── classes.txt
├── conversion_manifest.json
├── images\train, images\val, images\test
└── labels\train, labels\val
''')
    add_table(doc, ["Phần dữ liệu", "Số ảnh", "Số tệp nhãn", "Số hình chữ nhật"], [
        ["Huấn luyện", "18.000", "18.000", "218.044"],
        ["Kiểm tra trong khi huấn luyện", "2.000", "2.000", "24.022"],
        ["Ảnh xem thử cuối cùng", "5.000", "0", "Không có nhãn công khai"],
    ])
    doc.add_picture(str(class_chart), width=Inches(6.6))
    add_caption(doc, "Phân bố dữ liệu: ô tô chiếm phần lớn, các loại xe khác ít hơn rõ rệt")
    add_note(doc, "Không dùng nhầm bộ dữ liệu cũ", "Thư mục mapillary_yolo_human_vehicles_yolo hiện có số ảnh thực tế không khớp tệp thống kê do còn ảnh cũ. Nên dùng bản v2 hoặc tạo một thư mục mới hoàn toàn.", RED)

    add_heading(doc, "4.6 Huấn luyện model phương tiện", 2)
    add_table(doc, ["Tham số", "Giá trị dùng lại"], [
        ["Model ban đầu", "yolo26l.pt"],
        ["Kích thước ảnh", "1280"],
        ["Số ảnh xử lý cùng lúc", "2"],
        ["Số vòng huấn luyện", "40"],
        ["GPU", "0"],
        ["Số tiến trình đọc dữ liệu", "4"],
        ["Giữ kết quả giống nhau khi chạy lại", "seed=42, deterministic=True"],
        ["Tăng cường dữ liệu", "Tắt trong giai đoạn tạo model production hiện tại"],
        ["Độ chính xác số học", "AMP=True để giảm bộ nhớ GPU"],
    ])
    add_para(doc, "Tạo tệp train_vehicle.py với nội dung sau:")
    add_code(doc, r'''
from ultralytics import YOLO

model = YOLO(r".\yolo26l.pt")
model.train(
    data=r"data\datasets\mapillary_yolo_human_vehicles_yolo_v2\data.yaml",
    project=r"runs\train",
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
    add_code(doc, r'''
.\.venv\Scripts\python.exe .\train_vehicle.py
''')
    add_para(doc, "Sau khi chạy, lấy tệp weights\\best.pt. Model đang dùng hiện nay đạt mAP50 khoảng 0,544 và mAP50-95 khoảng 0,356 trên tập validation. Đây là mốc tham khảo để biết lần huấn luyện mới có bị giảm chất lượng nhiều hay không.")
    doc.add_picture(str(result_chart), width=Inches(6.6))
    add_caption(doc, "Kết quả của lần huấn luyện đã tạo model phương tiện đang dùng")

    add_heading(doc, "5. Model 2 — Tìm vị trí biển số", 1)
    add_heading(doc, "5.1 Cấu trúc dữ liệu", 2)
    add_code(doc, r'''
data\datasets\vietnamese_license_plates_franceto\splits\
├── data.yaml
├── train\images và train\labels
├── val\images và val\labels
└── test\images và test\labels
''')
    add_table(doc, ["Phần dữ liệu", "Số ảnh", "Số biển số được đánh dấu"], [
        ["Huấn luyện", "2.036", "2.713"],
        ["Kiểm tra trong khi huấn luyện", "146", "191"],
        ["Kiểm tra cuối", "73", "94"],
        ["Tổng", "2.255", "2.998"],
    ])
    add_para(doc, "Mỗi dòng nhãn có dạng 0 x_tâm y_tâm chiều_rộng chiều_cao. Số 0 có nghĩa là biển số vì dữ liệu này chỉ có một loại đối tượng.")
    add_note(doc, "Phải sửa tên lớp khi huấn luyện", "Tệp data.yaml gốc đặt tên lớp là Bien-so. Chương trình nhận diện hiện tại chỉ chấp nhận tên plate hoặc License_Plate. Nhãn số 0 không cần sửa; chỉ cần dùng tệp cấu hình mới dưới đây.", RED)
    add_code(doc, r'''
# Lưu thành:
# data\datasets\vietnamese_license_plates_franceto\splits\data_runtime.yaml
path: data/datasets/vietnamese_license_plates_franceto/splits
train: train/images
val: val/images
test: test/images
names:
  0: plate
''')

    add_heading(doc, "5.2 Tham số huấn luyện", 2)
    add_para(doc, "Các giá trị dưới đây lấy từ notebook cũ train_yolo11s_vietnamese_plate_colab.ipynb:")
    add_table(doc, ["Tham số", "Giá trị"], [
        ["Model ban đầu", "yolo11s.pt"],
        ["Kích thước ảnh", "640"],
        ["Số vòng / dừng sớm", "100 / 25 vòng không cải thiện"],
        ["Số ảnh cùng lúc", "0,70: chương trình tự chọn để dùng khoảng 70% bộ nhớ GPU"],
        ["GPU / số tiến trình đọc", "0 / 4"],
        ["seed", "42"],
        ["Lưu model định kỳ", "Mỗi 10 vòng"],
        ["Thay đổi ảnh khi huấn luyện", "Lật ngang 50%; xoay tối đa 3°; dịch 10%; co giãn 50%; thay đổi màu; ghép ảnh"],
    ])
    add_para(doc, "Tạo tệp train_plate.py:")
    add_code(doc, r'''
from ultralytics import YOLO

model = YOLO("yolo11s.pt")
model.train(
    data=r"data\datasets\vietnamese_license_plates_franceto\splits\data_runtime.yaml",
    project=r"runs\train", name="plate_detector_rebuild",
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
    add_code(doc, r'''
.\.venv\Scripts\python.exe .\train_plate.py
''')
    add_heading(doc, "5.3 Chọn model nào để dùng", 2)
    add_table(doc, ["Model", "Nguồn", "Khi nào dùng"], [
        ["plate__yolo11s__nhandienbienso-local.pt", "Được huấn luyện từ dataset trên máy; tên lớp plate", "Dùng khi cần tự làm lại đầy đủ bằng dữ liệu hiện có."],
        ["plate__yolo11l__morsetech-huggingface-v1l.pt", "Model YOLO11l từ nguồn bên ngoài; tên lớp License_Plate", "Đây là model chương trình đang dùng mặc định và có kết quả tốt hơn một chút."],
    ])
    add_note(doc, "Giới hạn tái tạo", "Dữ liệu gốc đã dùng để huấn luyện model YOLO11l Morsetech không có trong .. Vì vậy có thể làm lại model YOLO11s bằng dữ liệu local, nhưng không thể tạo lại chính xác model YOLO11l Morsetech chỉ từ các tệp hiện có.", AMBER)

    add_heading(doc, "6. Model 3 — Nhận diện ký tự", 1)
    add_heading(doc, "6.1 Cấu trúc dữ liệu", 2)
    add_code(doc, r'''
data\datasets\dataset_number_plate\
├── data.yaml
├── images\train, images\val, images\test
└── labels\train, labels\val, labels\test
''')
    add_table(doc, ["Phần dữ liệu", "Số ảnh JPG", "Số ký tự được đánh dấu"], [
        ["Huấn luyện", "2.560", "21.662"],
        ["Kiểm tra trong khi huấn luyện", "548", "4.653"],
        ["Kiểm tra cuối", "550", "4.661"],
        ["Tổng", "3.658", "30.976"],
    ])
    add_note(doc, "Không đếm nhầm ảnh", "Trong thư mục train và val có thêm tệp .npy. Đây chỉ là bản lưu tạm giúp đọc ảnh nhanh hơn, không phải ảnh mới. Chỉ đếm các tệp JPG khi kiểm kê dữ liệu.", LIGHT_BLUE)
    add_para(doc, "Mỗi tệp TXT chứa nhiều dòng, mỗi dòng là một ký tự. Hình chữ nhật bao quanh từng ký tự cũng dùng công thức tâm và kích thước đã giải thích ở mục 4.3.")

    add_heading(doc, "6.2 Danh sách 31 ký tự", 2)
    add_code(doc, "0 1 2 3 4 5 6 7 8 9 A B C D E F G H K L M N P R S T U V X Y Z")
    add_para(doc, "Số thứ tự bắt đầu từ 0 và phải giữ nguyên đúng thứ tự trên. Ví dụ: lớp 0 là ký tự 0, lớp 9 là ký tự 9, lớp 10 là A, lớp 18 là K và lớp 30 là Z.")
    add_note(doc, "Không tự ý đổi danh sách", "Nếu thêm, bớt hoặc đổi thứ tự ký tự, chương trình sẽ không nạp model. Bộ hiện tại không có I, J, O, Q và W.", RED)
    add_para(doc, "Dữ liệu chữ hiếm ít hơn nhiều so với chữ số. Ví dụ R chỉ có 26 mẫu, Y có 34 và Z có 35, trong khi số 5 có 3.951 mẫu. Khi bổ sung dữ liệu nên ưu tiên các chữ hiếm.")

    add_heading(doc, "6.3 Tham số huấn luyện", 2)
    add_table(doc, ["Tham số", "Giá trị đã tạo model hiện tại"], [
        ["Model ban đầu", "yolo11l.pt"],
        ["Kích thước ảnh", "640"],
        ["Số vòng / dừng sớm", "100 / 100"],
        ["Số ảnh cùng lúc", "10"],
        ["GPU / số tiến trình đọc", "0 / 8"],
        ["Cách lưu tạm dữ liệu", "cache='disk'"],
        ["seed", "0"],
        ["Thay đổi ảnh", "Thay đổi màu, dịch 10%, co giãn 50%, lật ngang 50%, ghép ảnh"],
        ["Tắt ghép ảnh", "10 vòng cuối"],
    ])
    add_note(doc, "Tên model có thể gây nhầm", "Tên thư mục cũ có chữ b16, nhưng tệp tham số thực tế ghi số ảnh cùng lúc là 10. Khi làm lại theo kết quả cũ, dùng batch=10.", AMBER)
    add_para(doc, "Tạo tệp train_characters.py:")
    add_code(doc, r'''
from ultralytics import YOLO

model = YOLO("yolo11l.pt")
model.train(
    data=r"data\datasets\dataset_number_plate\data.yaml",
    project=r"runs\train", name="plate_characters_rebuild",
    epochs=100, patience=100, imgsz=640, batch=10,
    device=0, workers=8, cache="disk", pretrained=True, amp=True,
    optimizer="auto", cos_lr=False,
    hsv_h=0.015, hsv_s=0.7, hsv_v=0.4,
    translate=0.1, scale=0.5, fliplr=0.5,
    mosaic=1.0, mixup=0.0, close_mosaic=10,
    seed=0, deterministic=True, val=True, plots=True,
)
''')
    add_code(doc, r'''
.\.venv\Scripts\python.exe .\train_characters.py
''')
    add_para(doc, "Model hiện tại đạt mAP50 khoảng 0,992 và mAP50-95 khoảng 0,989. Đây là kết quả rất cao trên tập validation hiện có. Tuy nhiên vẫn phải thử trên ảnh biển thật vì model chỉ tìm ký tự; chương trình còn phải ghép các ký tự thành một biển số hoàn chỉnh.")

    add_heading(doc, "7. Kiểm tra model sau khi huấn luyện", 1)
    add_para(doc, "Mỗi thư mục huấn luyện có hai tệp quan trọng:")
    add_bullets(doc, [
        "weights\\best.pt: model cho kết quả kiểm tra tốt nhất; dùng để chạy thực tế.",
        "weights\\last.pt: model ở vòng cuối; chỉ dùng khi muốn tiếp tục huấn luyện.",
    ])
    add_para(doc, "Ví dụ kiểm tra model ký tự:")
    add_code(doc, r'''
from ultralytics import YOLO

model = YOLO(r"runs\train\plate_characters_rebuild\weights\best.pt")
model.val(
    data=r"data\datasets\dataset_number_plate\data.yaml",
    split="val", imgsz=640, batch=10, device=0, plots=True,
)
''')
    add_heading(doc, "7.1 Các con số cần hiểu", 2)
    add_table(doc, ["Tên kết quả", "Giải thích đơn giản"], [
        ["Precision", "Trong những đối tượng model báo có, tỷ lệ báo đúng là bao nhiêu."],
        ["Recall", "Trong những đối tượng thực sự có trong ảnh, model tìm được bao nhiêu."],
        ["mAP50", "Điểm tổng hợp, chấp nhận hình chữ nhật khớp ở mức tương đối."],
        ["mAP50-95", "Điểm nghiêm ngặt hơn; hình chữ nhật phải khớp chính xác hơn."],
    ])
    add_para(doc, "Không chỉ nhìn một con số chung. Cần mở confusion_matrix.png, ảnh dự đoán validation và kết quả theo từng loại xe/ký tự. Với model ký tự, phải đặc biệt xem các chữ ít dữ liệu như R, Y, Z, N và G.")

    add_heading(doc, "8. Đưa ba model vào chương trình", 1)
    add_para(doc, "Mở tệp pipeline\\configs\\default.yaml và đặt đúng ba đường dẫn:")
    add_code(doc, r'''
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
    add_heading(doc, "8.1 Ý nghĩa các giá trị chính", 2)
    add_table(doc, ["Giá trị", "Ý nghĩa"], [
        ["conf", "Mức tin cậy tối thiểu để giữ kết quả. Tăng lên sẽ ít báo nhầm hơn nhưng có thể bỏ sót."],
        ["iou", "Mức dùng để gộp các hình chữ nhật bị trùng nhau."],
        ["imgsz", "Kích thước ảnh đưa vào model. Lớn hơn thường nhìn được vật nhỏ tốt hơn nhưng chạy chậm và tốn bộ nhớ hơn."],
        ["frame_stride=1", "Xử lý mọi khung hình. Đặt 2 nghĩa là chỉ xử lý cách một khung hình."],
        ["precision=fp16", "Dùng số có độ chính xác thấp hơn để chạy GPU nhanh và nhẹ hơn."],
        ["prefetch_frames=8", "Đọc trước 8 khung hình để GPU ít phải chờ."],
        ["microbatch_frames=4", "Gom phần ảnh của 4 khung hình rồi đưa vào model biển số/ký tự cùng lúc."],
        ["padding=0.10", "Nới thêm 10% quanh xe hoặc biển số trước khi cắt ảnh."],
        ["min_character_confidence=0.35", "Bỏ ký tự có độ tin cậy thấp hơn 35%."],
    ])

    add_heading(doc, "9. Cách chương trình đọc một video", 1)
    add_numbered(doc, [
        "Đọc từng khung hình của video.",
        "Tìm xe và gán một số nhận dạng cho mỗi xe để theo dõi xe qua nhiều khung hình.",
        "Chỉ giữ ô tô, xe máy, xe buýt và xe tải để tìm biển số.",
        "Cắt phần ảnh quanh xe và tìm biển số trong phần ảnh đó.",
        "Cắt phần ảnh biển số và tìm từng ký tự.",
        "Sắp ký tự từ trái sang phải; nếu biển hai dòng thì xếp dòng trên trước, dòng dưới sau.",
        "Kiểm tra chuỗi có giống biển số Việt Nam hay không.",
        "So sánh nhiều lần nhìn thấy cùng một xe và chọn kết quả tốt nhất.",
        "Ghi results.json; nếu được yêu cầu thì ghi thêm video có vẽ hình chữ nhật và biển số.",
    ])
    add_note(doc, "Vì sao phải dùng nhiều khung hình", "Một khung hình có thể mờ, chói hoặc bị che. Cùng một xe xuất hiện ở nhiều khung hình nên chương trình có thể chọn lần nhìn rõ nhất thay vì chỉ tin một ảnh.", LIGHT_BLUE)

    add_heading(doc, "10. Chạy thử", 1)
    add_heading(doc, "10.1 Kiểm tra tệp trước khi chạy", 2)
    add_code(doc, r'''
cd .
.\.venv\Scripts\python.exe API\process_video_api_gpu.py --dry-run
''')
    add_para(doc, "Nếu không báo lỗi, ba model và tệp cấu hình đã được tìm thấy.")
    add_heading(doc, "10.2 Chạy một ảnh", 2)
    add_code(doc, r'''
$env:PYTHONPATH = "pipeline\src"
.\.venv\Scripts\python.exe -m plate_pipeline `
  --image "samples\frame.jpg" `
  --output ".\runs" `
  --config "pipeline\configs\default.yaml" `
  --device 0 --save-crops
''')
    add_para(doc, "Kết quả cần có: annotated.jpg, results.json và thư mục crops.")
    add_heading(doc, "10.3 Chạy một video", 2)
    add_code(doc, r'''
$env:PYTHONPATH = "pipeline\src"
.\.venv\Scripts\python.exe -m plate_pipeline `
  --input "samples\input.mp4" `
  --output ".\runs" `
  --config "pipeline\configs\default.yaml" `
  --device 0 --save-video
''')
    add_para(doc, "Kết quả cần có: results.json, performance.json và annotated.mp4. Video kết quả hiện không giữ âm thanh của video gốc.")

    add_heading(doc, "11. Kiểm tra kết quả cuối cùng", 1)
    add_table(doc, ["Nội dung kiểm tra", "Kết quả đạt"], [
        ["Dữ liệu phương tiện", "18.000 ảnh train, 2.000 ảnh val; số ảnh và tệp nhãn khớp nhau."],
        ["Dữ liệu biển số", "2.255 ảnh, 2.998 biển số; model có tên lớp plate hoặc License_Plate."],
        ["Dữ liệu ký tự", "3.658 ảnh JPG, 30.976 ký tự; đúng 31 lớp và đúng thứ tự."],
        ["Model", "Cả ba tệp best.pt mở được và tên lớp đúng."],
        ["Ảnh thử", "Vị trí xe, biển và ký tự nằm đúng trên ảnh; results.json đọc được."],
        ["Video thử", "Một xe giữ được cùng số nhận dạng qua nhiều khung hình; thời gian xuất hiện hợp lý."],
        ["Biển số", "Ảnh rõ cho kết quả đúng; ảnh không đủ rõ trả unknown thay vì ghép bừa."],
        ["Bộ nhớ GPU", "Không báo hết bộ nhớ trong video thử đại diện."],
    ])

    add_heading(doc, "12. Lỗi thường gặp và cách xử lý", 1)
    add_table(doc, ["Thông báo hoặc hiện tượng", "Cách kiểm tra"], [
        ["Không tìm thấy config_v2.0.json", "Đường dẫn dataset-root chưa trỏ đúng thư mục Mapillary gốc."],
        ["Thiếu JSON của ảnh", "Tên ảnh và tên tệp polygon phải giống nhau."],
        ["Cannot hardlink", "Dùng --image-mode copy."],
        ["Output is not empty", "Dùng một thư mục mới; không trộn với lần chuyển đổi cũ."],
        ["Model classes are incompatible", "Kiểm tra tên và thứ tự lớp. Model biển phải là plate/License_Plate; model ký tự phải đúng 31 lớp."],
        ["GPU hết bộ nhớ", "Giảm batch. Với model phương tiện 1280, giảm từ 2 xuống 1 nếu cần."],
        ["Không thấy người hoặc xe đạp trong kết quả", "Chương trình hiện chỉ đưa bốn loại xe có biển số vào kết quả cuối."],
        ["Đọc sai biển hai dòng", "Kiểm tra ảnh crop biển, thứ tự bbox ký tự và chất lượng các ký tự hiếm."],
        ["Nhiều kết quả unknown", "Xem ảnh crop; giảm nhẹ ngưỡng ký tự hoặc bổ sung dữ liệu ảnh mờ/chói/nghiêng, sau đó đánh giá lại."],
    ])

    add_heading(doc, "13. Những việc nên làm trước khi đưa vào sử dụng", 1)
    add_bullets(doc, [
        "Thử trên video thật từ từng loại camera, cả ngày và đêm.",
        "Lưu riêng model, tệp cấu hình và kết quả của mỗi lần huấn luyện.",
        "Ghi mã kiểm tra SHA-256 của model để biết chắc đang dùng đúng tệp.",
        "Không để tài khoản và mật khẩu máy chủ trong mã nguồn. Chuyển sang biến môi trường và đổi lại mật khẩu đang dùng.",
        "Chỉ cho phép các máy cần thiết truy cập cổng API nội bộ.",
        "Theo dõi tỷ lệ tìm thấy xe, tìm thấy biển, đọc đúng toàn bộ biển và tỷ lệ unknown; không chỉ theo dõi điểm của từng model riêng lẻ.",
    ])

    add_heading(doc, "Phụ lục — Tệp cần lưu để có thể làm lại", 1)
    add_table(doc, ["Nhóm", "Tệp/thư mục cần lưu"], [
        ["Mã chuyển dữ liệu", r"tools\dataset\convert_mapillary_to_yolo_no_group.py"],
        ["Dữ liệu", r"Ba thư mục dataset và các tệp data.yaml"],
        ["Notebook", r"notebooks\*.ipynb"],
        ["Mỗi lần huấn luyện", "args.yaml, results.csv, ảnh biểu đồ, weights/best.pt, weights/last.pt"],
        ["Chương trình chạy", r"pipeline và configs"],
        ["Model đang dùng", r"weights\*.pt"],
    ])
    add_heading(doc, "Mã kiểm tra của ba model hiện tại", 2)
    add_table(doc, ["Model", "SHA-256"], [
        ["Phương tiện", "254c62efdb496e8415b28abe64dc3b67f51134d7cef167b91657faddf4377853"],
        ["Tìm biển số YOLO11l", "f3d25e066e4ff41c64c2bcbf4fd35fa85abaad5a37769b61c804de8f3291ff2c"],
        ["Ký tự YOLO11l", "81ae55228ed8f50d07f34e0c8672e08237174bf172cc022fd582bdc9f9d55453"],
    ])

    settings = doc.settings._element
    update_fields = OxmlElement("w:updateFields")
    update_fields.set(qn("w:val"), "true")
    settings.append(update_fields)

    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    doc.save(OUTPUT)
    with ZipFile(OUTPUT) as archive:
        if archive.testzip() is not None:
            raise RuntimeError("Tệp Word bị lỗi cấu trúc ZIP")
    reopened = Document(OUTPUT)
    required = [
        "4.3 Cách đổi đường viền thành hình chữ nhật",
        "5. Model 2 — Tìm vị trí biển số",
        "6. Model 3 — Nhận diện ký tự",
        "10. Chạy thử",
    ]
    text = "\n".join(p.text for p in reopened.paragraphs)
    if not all(item in text for item in required):
        raise RuntimeError("Tệp Word thiếu phần bắt buộc")
    print(
        f"VALID: {OUTPUT} | {OUTPUT.stat().st_size} bytes | "
        f"{len(reopened.paragraphs)} paragraphs | {len(reopened.tables)} tables | "
        f"{len(reopened.inline_shapes)} figures"
    )


if __name__ == "__main__":
    build_document()
