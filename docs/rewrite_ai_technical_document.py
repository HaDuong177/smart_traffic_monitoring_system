from __future__ import annotations

from pathlib import Path
from zipfile import ZipFile

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor

from generate_technical_document import (
    AMBER,
    BLUE,
    LIGHT_BLUE,
    RED,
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


PROJECT = Path(__file__).resolve().parents[1]
OUTPUT = PROJECT / "docs" / "Tài liệu kỹ thuật - phần AI.docx"


def stage_summary(doc: Document, rows: list[list[str]]) -> None:
    add_table(doc, ["Nội dung", "Mô tả"], rows)


def build_document() -> None:
    class_chart, train_chart = create_charts()
    doc = Document()
    configure_styles(doc)
    configure_page(doc)
    doc.core_properties.title = "Tài liệu kỹ thuật - phần AI"
    doc.core_properties.subject = "Quy trình tuần tự để tái tạo hệ thống nhận diện phương tiện và biển số"
    doc.core_properties.author = "Project YOLO Detector Plate"

    # Trang bìa
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_before = Pt(70)
    r = p.add_run("TÀI LIỆU KỸ THUẬT – PHẦN AI")
    r.bold = True
    r.font.size = Pt(18)
    r.font.color.rgb = RGBColor.from_string(BLUE)
    p = doc.add_paragraph(style="Title")
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.add_run("QUY TRÌNH TÁI TẠO HỆ THỐNG\nNHẬN DIỆN PHƯƠNG TIỆN VÀ BIỂN SỐ")
    p = doc.add_paragraph(style="Subtitle")
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.add_run("Hướng dẫn tuần tự từ dữ liệu ban đầu đến kết quả nhận diện ảnh và video")
    bar = doc.add_table(rows=1, cols=1)
    set_cell_shading(bar.cell(0, 0), BLUE)
    doc.add_paragraph()
    add_table(doc, ["Thông tin", "Nội dung"], [
        ["Mục đích", "Giúp người đọc hiểu cách hệ thống hoạt động và có thể thực hiện lại từng giai đoạn."],
        ["Phạm vi", "Chuẩn bị ba bộ dữ liệu, huấn luyện ba model, ghép model và chạy nhận diện."],
        ["Nguồn đối chiếu", r"data\datasets, notebooks, runs\train, weights, tools và repository hiện tại."],
        ["Ngày cập nhật", "05/09/2026"],
        ["Môi trường đã kiểm tra", "Windows, Python 3.11, Ultralytics 8.4.117, GPU NVIDIA RTX 3060 Ti 8 GB"],
    ])
    doc.add_page_break()

    add_heading(doc, "Mục lục", 1)
    p = doc.add_paragraph()
    add_field(p, 'TOC \\o "1-3" \\h \\z \\u')
    add_note(doc, "Cập nhật mục lục", "Khi mở bằng Microsoft Word, nhấn Ctrl+A, sau đó nhấn F9 và chọn cập nhật toàn bộ.", LIGHT_BLUE)
    doc.add_page_break()

    # Phần giới thiệu hoạt động hệ thống
    add_heading(doc, "1. Hệ thống hoạt động như thế nào?", 1)
    add_para(doc, "Hệ thống nhận một ảnh hoặc một video giao thông và trả về danh sách phương tiện, thời gian xuất hiện, vị trí trên hình và biển số đọc được. Nếu ảnh biển số không đủ rõ, hệ thống trả về unknown thay vì cố ghép thành một biển số không chắc chắn.")
    add_para(doc, "Hệ thống dùng ba model nối tiếp nhau. Đầu ra của model trước được cắt thành ảnh nhỏ và dùng làm đầu vào cho model sau. Cách làm này giúp mỗi model chỉ tập trung vào một nhiệm vụ.")
    add_table(doc, ["Bước hoạt động", "Đầu vào", "Việc thực hiện", "Đầu ra"], [
        ["1. Tìm phương tiện", "Ảnh hoặc một khung hình video", "Tìm ô tô, xe máy, xe buýt và xe tải", "Vị trí và loại của từng xe"],
        ["2. Theo dõi xe", "Vị trí xe ở các khung hình liên tiếp", "Giữ cùng một mã số cho cùng một xe", "Lịch sử xuất hiện của từng xe"],
        ["3. Tìm biển số", "Phần ảnh được cắt quanh từng xe", "Tìm hình chữ nhật bao biển số", "Vị trí biển số trong xe"],
        ["4. Tìm ký tự", "Phần ảnh được cắt quanh biển số", "Tìm và phân loại từng số, chữ", "Danh sách ký tự cùng vị trí"],
        ["5. Ghép biển số", "Danh sách ký tự", "Xếp theo dòng và từ trái sang phải", "Một chuỗi biển số"],
        ["6. Chọn kết quả cuối", "Nhiều lần đọc cùng một xe", "Ưu tiên chuỗi đúng dạng và xuất hiện ổn định", "Biển số cuối hoặc unknown"],
        ["7. Ghi kết quả", "Xe, biển số và lịch sử vị trí", "Tạo JSON, ảnh nhỏ đại diện và video đánh dấu nếu cần", "Tệp kết quả dùng cho ứng dụng"],
    ])

    add_heading(doc, "1.1 Luồng dữ liệu từ đầu đến cuối", 2)
    add_code(doc, "Ảnh/video\n    ↓\nModel 1: tìm phương tiện\n    ↓  ảnh nhỏ của từng xe\nModel 2: tìm biển số\n    ↓  ảnh nhỏ của từng biển số\nModel 3: tìm từng ký tự\n    ↓  danh sách ký tự\nXếp ký tự + kiểm tra dạng biển Việt Nam\n    ↓\nSo sánh nhiều khung hình của cùng một xe\n    ↓\nresults.json + ảnh/video kết quả")
    add_para(doc, "Ba model phải được huấn luyện bằng ba bộ dữ liệu khác nhau. Vì vậy tài liệu đi lần lượt qua việc tạo dữ liệu và huấn luyện từng model, sau đó mới ghép chúng vào chương trình.")

    add_heading(doc, "1.2 Kết quả cuối cùng gồm những gì?", 2)
    add_table(doc, ["Kết quả", "Ý nghĩa"], [
        ["object_id", "Mã số của xe trong video."],
        ["class", "Loại xe: car, motorcycle, bus hoặc truck."],
        ["note", "Biển số đọc được, unknown hoặc DETECTED khi chỉ tìm vị trí biển."],
        ["start_time_ms / end_time_ms", "Thời gian xe bắt đầu và kết thúc xuất hiện."],
        ["detections", "Danh sách vị trí của xe theo thời gian."],
        ["thumbnail", "Ảnh nhỏ rõ nhất dùng làm ảnh đại diện."],
    ])
    add_code(doc, r'''
[
  {
    "object_id": 17,
    "class": "car",
    "note": "29E08073",
    "start_time_ms": 20600,
    "end_time_ms": 21520,
    "thumbnail": "uploads/ai_events/17.jpg",
    "detections": [
      {"time_ms": 20600, "conf": 0.86,
       "bbox": [388.4, 140.0, 467.9, 181.0]}
    ]
  }
]
''')

    add_heading(doc, "1.3 Toàn bộ các giai đoạn cần thực hiện", 2)
    add_table(doc, ["Giai đoạn", "Kết quả của giai đoạn", "Được dùng ở đâu tiếp theo?"], [
        ["0. Cài môi trường", "Python và thư viện chạy được trên GPU", "Dùng cho mọi giai đoạn sau"],
        ["1. Chuyển dữ liệu Mapillary", "Bộ dữ liệu YOLO sáu lớp", "Dùng để huấn luyện model phương tiện"],
        ["2. Huấn luyện model phương tiện", "best.pt tìm được xe", "Dùng ở bước đầu của chương trình nhận diện"],
        ["3. Chuẩn bị dữ liệu biển số", "Bộ dữ liệu một lớp plate", "Dùng để huấn luyện model tìm biển"],
        ["4. Huấn luyện model tìm biển", "best.pt tìm được biển trong ảnh xe", "Nhận ảnh nhỏ của xe từ model 1"],
        ["5. Chuẩn bị dữ liệu ký tự", "Bộ dữ liệu 31 lớp", "Dùng để huấn luyện model ký tự"],
        ["6. Huấn luyện model ký tự", "best.pt tìm được từng ký tự", "Nhận ảnh nhỏ của biển từ model 2"],
        ["7. Ghép ba model", "Tệp cấu hình hoàn chỉnh", "Dùng để chạy ảnh/video"],
        ["8. Chạy nhận diện", "Thông tin theo từng khung hình", "Dùng để ghép kết quả theo xe"],
        ["9. Chọn và xuất kết quả", "JSON, ảnh nhỏ, ảnh/video đánh dấu", "Gửi cho phần mềm hoặc máy chủ"],
    ])

    # Giai đoạn 0
    add_heading(doc, "2. Giai đoạn 0 — Cài môi trường", 1)
    stage_summary(doc, [
        ["Cần có", "Windows, Python 3.11 và GPU NVIDIA. Có thể chạy CPU để kiểm tra nhưng sẽ chậm."],
        ["Mã nguồn cần có", r". và thư mục pipeline."],
        ["Đầu ra", "Môi trường .venv có thể nạp Ultralytics, PyTorch và nhìn thấy GPU."],
        ["Đầu ra được dùng tiếp", "Mọi lệnh chuyển dữ liệu, huấn luyện và nhận diện đều dùng Python trong .venv."],
    ])
    add_heading(doc, "2.1 Cấu trúc code cần có", 2)
    add_code(doc, r'''
.\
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
    add_heading(doc, "2.2 Cài đặt", 2)
    add_code(doc, r'''
cd .
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e ".\pipeline[dev]"
python -m pip install -r .\API\requirements_api.txt
''')
    add_heading(doc, "2.3 Kiểm tra đầu ra", 2)
    add_code(doc, r'''
.\.venv\Scripts\python.exe -c "import torch, ultralytics; print(ultralytics.__version__); print(torch.cuda.is_available())"
''')
    add_para(doc, "Kết quả mong đợi: Ultralytics 8.4.117 và dòng cuối là True. Nếu là False thì Python chưa nhận GPU; cần kiểm tra driver NVIDIA và bản PyTorch có CUDA.")

    # Giai đoạn 1
    add_heading(doc, "3. Giai đoạn 1 — Chuyển dữ liệu Mapillary sang YOLO", 1)
    stage_summary(doc, [
        ["Mục đích", "Tạo dữ liệu sáu lớp để model học cách tìm người và phương tiện."],
        ["Đầu vào", "Ảnh JPG, tệp JSON chứa đường viền đối tượng và config_v2.0.json của Mapillary."],
        ["Code thực hiện", r"tools\dataset\convert_mapillary_to_yolo_no_group.py"],
        ["Đầu ra", "images, labels, data.yaml, classes.txt và conversion_manifest.json."],
        ["Đầu ra được dùng tiếp", "data.yaml được đưa vào lệnh huấn luyện model phương tiện ở Giai đoạn 2."],
    ])
    add_heading(doc, "3.1 Cấu trúc đầu vào", 2)
    add_code(doc, r'''
data\raw\mapillary\
├── config_v2.0.json
├── training\
│   ├── images\*.jpg
│   └── v2.0\polygons\*.json
├── validation\
│   ├── images\*.jpg
│   └── v2.0\polygons\*.json
└── testing\images\*.jpg
''')
    add_para(doc, "Mỗi ảnh training và validation phải có một tệp JSON cùng tên. Ví dụ abc.jpg đi cùng abc.json. Phần testing chỉ có ảnh vì Mapillary không cung cấp nhãn công khai.")

    add_heading(doc, "3.2 Chọn sáu lớp", 2)
    add_table(doc, ["Số lớp", "Tên dùng trong model", "Đối tượng nguồn"], [
        ["0", "person", "Người đi bộ và người điều khiển xe"],
        ["1", "bicycle", "Xe đạp"],
        ["2", "bus", "Xe buýt"],
        ["3", "car", "Ô tô"],
        ["4", "motorcycle", "Xe máy"],
        ["5", "truck", "Xe tải"],
    ])
    add_note(doc, "Lưu ý về nhóm người", "Script có tên no_group nên nhãn person-group bị bỏ. Một số câu chú thích cũ trong script nói có giữ nhóm người nhưng cách chương trình thực sự chạy là không giữ.", RED)

    add_heading(doc, "3.3 Đổi đường viền polygon thành hình chữ nhật", 2)
    add_para(doc, "Mapillary dùng nhiều điểm nối nhau để bao sát đối tượng. Tập điểm này được gọi là polygon. YOLO dùng một hình chữ nhật, vì vậy chương trình lấy điểm trái nhất, phải nhất, trên cùng và dưới cùng để tạo hình chữ nhật bao hết đối tượng.")
    add_code(doc, "x_trái = x nhỏ nhất của các điểm      x_phải = x lớn nhất của các điểm\ny_trên = y nhỏ nhất của các điểm       y_dưới = y lớn nhất của các điểm\n\nchiều_rộng_box = x_phải - x_trái\nchiều_cao_box  = y_dưới - y_trên\ntâm_x = (x_trái + x_phải) / 2\ntâm_y = (y_trên + y_dưới) / 2")
    add_para(doc, "YOLO lưu tọa độ theo tỷ lệ từ 0 đến 1. Vì vậy phải chia tọa độ ngang cho chiều rộng ảnh và tọa độ dọc cho chiều cao ảnh:")
    add_code(doc, "x_YOLO = tâm_x / chiều_rộng_ảnh\ny_YOLO = tâm_y / chiều_cao_ảnh\nw_YOLO = chiều_rộng_box / chiều_rộng_ảnh\nh_YOLO = chiều_cao_box / chiều_cao_ảnh\n\nDòng nhãn: <số_lớp> <x_YOLO> <y_YOLO> <w_YOLO> <h_YOLO>")
    add_heading(doc, "3.3.1 Ví dụ tính", 3)
    add_para(doc, "Ảnh rộng 1.920 pixel, cao 1.080 pixel. Đường viền ô tô có x trái=100, x phải=500, y trên=200 và y dưới=600.")
    add_code(doc, "chiều_rộng_box = 500 - 100 = 400\nchiều_cao_box  = 600 - 200 = 400\ntâm_x = (100 + 500) / 2 = 300\ntâm_y = (200 + 600) / 2 = 400\n\nx_YOLO = 300 / 1920 = 0,15625\ny_YOLO = 400 / 1080 = 0,37037\nw_YOLO = 400 / 1920 = 0,20833\nh_YOLO = 400 / 1080 = 0,37037")
    add_para(doc, "Ô tô là lớp số 3. Tệp TXT sẽ có dòng:")
    add_code(doc, "3 0.15625000 0.37037037 0.20833333 0.37037037")
    add_bullets(doc, [
        "Điểm nằm ngoài ảnh được kéo về sát mép ảnh.",
        "Hình chữ nhật nhỏ hơn 1 pixel theo chiều rộng hoặc chiều cao bị bỏ.",
        "Ảnh không có đối tượng phù hợp vẫn có một tệp TXT rỗng. Những ảnh này giúp model học khi nào không nên báo có xe.",
    ])

    add_heading(doc, "3.4 Những dòng code chính", 2)
    add_para(doc, "Phần code dưới đây thể hiện đúng ba việc quan trọng: lấy bốn cạnh của polygon, tính tâm/kích thước và chia theo kích thước ảnh.")
    add_code(doc, r'''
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

    add_heading(doc, "3.5 Chạy theo ba bước", 2)
    add_para(doc, "Bước 1 — chỉ kiểm tra, chưa ghi gì:")
    add_code(doc, r'''
.\.venv\Scripts\python.exe tools\dataset\convert_mapillary_to_yolo_no_group.py `
  --dataset-root data\raw\mapillary `
  --output-root data\datasets\mapillary_yolo_rebuild
''')
    add_para(doc, "Bước 2 — chạy thử 20 ảnh mỗi phần:")
    add_code(doc, r'''
.\.venv\Scripts\python.exe tools\dataset\convert_mapillary_to_yolo_no_group.py `
  --dataset-root data\raw\mapillary `
  --output-root data\datasets\mapillary_smoke_test `
  --max-images-per-split 20 --workers 8 --execute
''')
    add_para(doc, "Bước 3 — tạo toàn bộ dữ liệu vào một thư mục mới:")
    add_code(doc, r'''
.\.venv\Scripts\python.exe tools\dataset\convert_mapillary_to_yolo_no_group.py `
  --dataset-root data\raw\mapillary `
  --output-root data\datasets\mapillary_yolo_rebuild `
  --image-mode hardlink --workers 8 --min-box-pixels 1 --execute
''')

    add_heading(doc, "3.6 Cấu trúc và số lượng đầu ra", 2)
    add_code(doc, r'''
mapillary_yolo_rebuild\
├── data.yaml
├── classes.txt
├── conversion_manifest.json
├── images\train, images\val, images\test
└── labels\train, labels\val
''')
    add_table(doc, ["Phần", "Ảnh", "Tệp nhãn", "Số đối tượng"], [
        ["train", "18.000", "18.000", "218.044"],
        ["val", "2.000", "2.000", "24.022"],
        ["test", "5.000", "0", "Không có nhãn công khai"],
    ])
    doc.add_picture(str(class_chart), width=Inches(6.6))
    add_caption(doc, "Phân bố đối tượng trong bộ dữ liệu Mapillary đã chuyển đổi")
    add_para(doc, "Tệp quan trọng nhất để chuyển sang giai đoạn sau là data.yaml. Nó cho Ultralytics biết vị trí ảnh train, ảnh val và thứ tự sáu lớp.")

    # Giai đoạn 2
    add_heading(doc, "4. Giai đoạn 2 — Huấn luyện model phương tiện", 1)
    stage_summary(doc, [
        ["Đầu vào", "data.yaml từ Giai đoạn 1 và model ban đầu yolo26l.pt."],
        ["Code cần có", "Ultralytics YOLO; không cần thay đổi code của chương trình nhận diện."],
        ["Đầu ra", "Một thư mục kết quả chứa biểu đồ, tham số và weights/best.pt."],
        ["Đầu ra được dùng tiếp", "best.pt được đặt vào weights và khai báo là models.object ở Giai đoạn 7."],
    ])
    add_heading(doc, "4.1 Tham số đã dùng", 2)
    add_table(doc, ["Tham số", "Giá trị", "Giải thích"], [
        ["model", "yolo26l.pt", "Model ban đầu trước khi học dữ liệu của dự án."],
        ["imgsz", "1280", "Ảnh lớn để nhìn rõ xe ở xa; tốn bộ nhớ hơn ảnh 640."],
        ["epochs", "40", "Model đi qua bộ dữ liệu 40 lần."],
        ["batch", "2", "GPU xử lý hai ảnh cùng lúc."],
        ["device / workers", "0 / 4", "Dùng GPU đầu tiên và bốn tiến trình đọc dữ liệu."],
        ["amp", "True", "Giảm bộ nhớ GPU và thường giúp chạy nhanh hơn."],
        ["seed", "42", "Giúp kết quả giữa các lần chạy ít thay đổi."],
        ["augmentation", "Tắt", "Lần tạo model production hiện tại không thay đổi màu, xoay, lật hay ghép ảnh."],
    ])
    add_heading(doc, "4.2 Code huấn luyện", 2)
    add_code(doc, r'''
from ultralytics import YOLO

model = YOLO(r".\yolo26l.pt")
model.train(
    data=r"data\datasets\mapillary_yolo_rebuild\data.yaml",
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
    add_para(doc, "Lưu đoạn trên thành train_vehicle.py rồi chạy:")
    add_code(doc, r'''
.\.venv\Scripts\python.exe .\train_vehicle.py
''')
    add_heading(doc, "4.3 Đầu ra và cách dùng tiếp", 2)
    add_code(doc, r'''
runs\train\vehicle_mapillary_1280_rebuild\
├── args.yaml
├── results.csv
├── results.png
├── confusion_matrix.png
└── weights\
    ├── best.pt
    └── last.pt
''')
    add_bullets(doc, [
        "best.pt là model cho kết quả tốt nhất; dùng để nhận diện.",
        "last.pt là trạng thái ở vòng cuối; dùng khi muốn tiếp tục huấn luyện.",
        "args.yaml lưu tham số đã chạy; phải giữ lại để có thể làm lại.",
        "results.csv và các biểu đồ cho biết chất lượng thay đổi theo từng vòng.",
    ])
    doc.add_picture(str(train_chart), width=Inches(6.6))
    add_caption(doc, "Kết quả lần huấn luyện đã tạo model phương tiện hiện tại")
    add_para(doc, "Model đang dùng đạt mAP50 khoảng 0,544 và mAP50-95 khoảng 0,356 trên tập val. Đây là mốc để so sánh với model làm lại.")
    add_code(doc, r'''
Copy-Item "runs\train\vehicle_mapillary_1280_rebuild\weights\best.pt" `
  "weights\object\pt\object__yolo26l__mapillary6_1280p_rebuild.pt"
''')
    add_para(doc, "Tệp vừa copy sẽ được khai báo trong phần models.object ở Giai đoạn 7.")

    # Giai đoạn 3
    add_heading(doc, "5. Giai đoạn 3 — Chuẩn bị dữ liệu tìm biển số", 1)
    stage_summary(doc, [
        ["Mục đích", "Tạo bộ dữ liệu một lớp để model học vị trí biển số trong ảnh."],
        ["Đầu vào", r"data\datasets\vietnamese_license_plates_franceto\splits."],
        ["Code hỗ trợ", r"notebooks\train_yolo11s_vietnamese_plate_colab.ipynb có phần kiểm tra dữ liệu."],
        ["Đầu ra", "Một tệp data_runtime.yaml có tên lớp plate và ba phần train/val/test hợp lệ."],
        ["Đầu ra được dùng tiếp", "data_runtime.yaml được đưa vào lệnh huấn luyện ở Giai đoạn 4."],
    ])
    add_heading(doc, "5.1 Cấu trúc dữ liệu", 2)
    add_code(doc, r'''
vietnamese_license_plates_franceto\splits\
├── data.yaml
├── train\images và train\labels
├── val\images và val\labels
└── test\images và test\labels
''')
    add_table(doc, ["Phần", "Ảnh/tệp nhãn", "Số biển số"], [
        ["train", "2.036 / 2.036", "2.713"],
        ["val", "146 / 146", "191"],
        ["test", "73 / 73", "94"],
        ["Tổng", "2.255 / 2.255", "2.998"],
    ])
    add_para(doc, "Mỗi dòng nhãn có dạng 0 x_tâm y_tâm chiều_rộng chiều_cao. Số 0 là lớp biển số. Các tọa độ được tính giống công thức ở Giai đoạn 1.")
    add_heading(doc, "5.2 Tạo tệp cấu hình tương thích với chương trình", 2)
    add_para(doc, "Tệp data.yaml gốc đặt tên lớp là Bien-so. Chương trình hiện chỉ nhận tên plate hoặc License_Plate. Không cần sửa hàng nghìn tệp TXT; chỉ cần tạo một tệp cấu hình mới với tên lớp plate.")
    add_code(doc, r'''
# Lưu tại:
# data\datasets\vietnamese_license_plates_franceto\splits\data_runtime.yaml
path: data/datasets/vietnamese_license_plates_franceto/splits
train: train/images
val: val/images
test: test/images
names:
  0: plate
''')
    add_heading(doc, "5.3 Kiểm tra đầu ra", 2)
    add_bullets(doc, [
        "Mỗi ảnh phải có một tệp TXT cùng tên.",
        "Mỗi dòng phải có đúng năm giá trị.",
        "Giá trị đầu tiên luôn là 0.",
        "Bốn giá trị còn lại nằm trong khoảng 0 đến 1; chiều rộng và chiều cao phải lớn hơn 0.",
        "Mở ngẫu nhiên ảnh và vẽ nhãn để chắc chắn hình chữ nhật nằm đúng trên biển số.",
    ])
    add_para(doc, "Kết quả dùng cho bước sau là data_runtime.yaml cùng toàn bộ ba thư mục train, val và test.")

    # Giai đoạn 4
    add_heading(doc, "6. Giai đoạn 4 — Huấn luyện model tìm biển số", 1)
    stage_summary(doc, [
        ["Đầu vào", "data_runtime.yaml từ Giai đoạn 3 và model ban đầu yolo11s.pt."],
        ["Code tham khảo", r"notebooks\train_yolo11s_vietnamese_plate_colab.ipynb."],
        ["Đầu ra", "weights/best.pt có một lớp tên plate."],
        ["Đầu ra được dùng tiếp", "Model nhận ảnh nhỏ của xe từ model phương tiện và trả vị trí biển số."],
    ])
    add_heading(doc, "6.1 Tham số", 2)
    add_table(doc, ["Tham số", "Giá trị", "Giải thích"], [
        ["model", "yolo11s.pt", "Model ban đầu nhỏ, phù hợp làm lại bằng dữ liệu local."],
        ["imgsz", "640", "Ảnh được đưa về kích thước 640 khi học."],
        ["epochs / patience", "100 / 25", "Tối đa 100 vòng; dừng nếu 25 vòng không tốt hơn."],
        ["batch", "0.70", "Ultralytics tự chọn số ảnh cùng lúc để dùng khoảng 70% bộ nhớ GPU."],
        ["device / workers", "0 / 4", "GPU đầu tiên và bốn tiến trình đọc dữ liệu."],
        ["seed", "42", "Giúp lần chạy có thể so sánh."],
        ["thay đổi ảnh", "Lật ngang, xoay 3°, dịch 10%, co giãn 50%, đổi màu và ghép ảnh", "Tạo thêm tình huống để model bền hơn."],
    ])
    add_heading(doc, "6.2 Code huấn luyện", 2)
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
    add_heading(doc, "6.3 Đầu ra và cách dùng tiếp", 2)
    add_code(doc, r'''
runs\train\plate_detector_rebuild\
├── args.yaml, results.csv, các biểu đồ
└── weights\best.pt, weights\last.pt
''')
    add_para(doc, "Copy best.pt sang weights và khai báo nó ở models.plate. Trước khi dùng, kiểm tra tên lớp của model là plate.")
    add_code(doc, r'''
from ultralytics import YOLO
model = YOLO(r"runs\train\plate_detector_rebuild\weights\best.pt")
print(model.names)       # Kết quả mong đợi: {0: 'plate'}
''')
    add_note(doc, "Model đang dùng hiện tại", "default.yaml đang dùng plate__yolo11l__morsetech-huggingface-v1l.pt có lớp License_Plate. Dữ liệu gốc dùng để huấn luyện model này không có trong .. Vì vậy có thể làm lại model YOLO11s từ dữ liệu local, nhưng không thể tạo lại chính xác model Morsetech chỉ từ các tệp hiện có.", AMBER)

    # Giai đoạn 5
    add_heading(doc, "7. Giai đoạn 5 — Chuẩn bị dữ liệu ký tự", 1)
    stage_summary(doc, [
        ["Mục đích", "Tạo dữ liệu để model tìm và phân loại từng ký tự trong ảnh biển số."],
        ["Đầu vào", r"data\datasets\dataset_number_plate."],
        ["Đầu ra", "data.yaml, ảnh và nhãn của 31 lớp ký tự đã được kiểm tra."],
        ["Đầu ra được dùng tiếp", "data.yaml được đưa vào lệnh huấn luyện model ký tự ở Giai đoạn 6."],
    ])
    add_heading(doc, "7.1 Cấu trúc dữ liệu", 2)
    add_code(doc, r'''
dataset_number_plate\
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
    add_table(doc, ["Phần", "Ảnh JPG", "Tệp nhãn", "Số ký tự"], [
        ["train", "2.560", "2.560", "21.662"],
        ["val", "548", "548", "4.653"],
        ["test", "550", "550", "4.661"],
        ["Tổng", "3.658", "3.658", "30.976"],
    ])
    add_note(doc, "Các tệp .npy", "Trong images/train và images/val có các tệp .npy do chế độ cache=disk tạo ra. Đây không phải ảnh mới. Khi đếm dữ liệu chỉ đếm JPG.", LIGHT_BLUE)
    add_para(doc, "Một ảnh biển số có nhiều ký tự nên một tệp TXT có nhiều dòng. Mỗi dòng mô tả hình chữ nhật của một ký tự theo cùng công thức YOLO đã nêu ở Giai đoạn 1.")

    add_heading(doc, "7.2 Thứ tự 31 lớp", 2)
    add_code(doc, "0 1 2 3 4 5 6 7 8 9 A B C D E F G H K L M N P R S T U V X Y Z")
    add_table(doc, ["Khoảng số lớp", "Ký tự"], [
        ["0 đến 9", "Các chữ số 0 đến 9"],
        ["10 đến 17", "A, B, C, D, E, F, G, H"],
        ["18 đến 24", "K, L, M, N, P, R, S"],
        ["25 đến 30", "T, U, V, X, Y, Z"],
    ])
    add_note(doc, "Phải giữ nguyên thứ tự", "Chương trình kiểm tra đúng 31 lớp theo thứ tự trên. Không có I, J, O, Q và W. Nếu đổi thứ tự, ký tự đọc ra sẽ sai hoặc model sẽ bị từ chối.", RED)
    add_para(doc, "Các chữ R, Y, Z, N và G có ít mẫu hơn nhiều so với chữ số. Khi bổ sung dữ liệu nên ưu tiên các chữ này.")

    add_heading(doc, "7.3 Kiểm tra đầu ra", 2)
    add_bullets(doc, [
        "Số ảnh JPG và số tệp TXT bằng nhau ở từng phần.",
        "Số lớp nằm từ 0 đến 30.",
        "Mỗi hình chữ nhật ôm đúng một ký tự, không ôm cả biển.",
        "Không chia cùng một biển số hoặc các ảnh gần giống nhau sang cả train và val/test.",
        "data.yaml giữ nguyên thứ tự 31 lớp.",
    ])

    # Giai đoạn 6
    add_heading(doc, "8. Giai đoạn 6 — Huấn luyện model ký tự", 1)
    stage_summary(doc, [
        ["Đầu vào", "data.yaml từ Giai đoạn 5 và model ban đầu yolo11l.pt."],
        ["Dấu vết lần train cũ", r"runs\train\plate_char_yolo11l_b16-2\args.yaml và results.csv."],
        ["Đầu ra", "weights/best.pt có đúng 31 lớp ký tự."],
        ["Đầu ra được dùng tiếp", "Model nhận ảnh nhỏ của biển số và trả danh sách ký tự ở Giai đoạn 8."],
    ])
    add_heading(doc, "8.1 Tham số", 2)
    add_table(doc, ["Tham số", "Giá trị", "Giải thích"], [
        ["model", "yolo11l.pt", "Model ban đầu trước khi học ký tự biển số."],
        ["imgsz", "640", "Kích thước ảnh đưa vào model."],
        ["epochs / patience", "100 / 100", "Huấn luyện đủ 100 vòng nếu không có lỗi."],
        ["batch", "10", "Xử lý 10 ảnh biển cùng lúc."],
        ["device / workers", "0 / 8", "GPU đầu tiên và tám tiến trình đọc dữ liệu."],
        ["cache", "disk", "Tạo tệp .npy để lần đọc sau nhanh hơn."],
        ["seed", "0", "Giá trị đã dùng trong lần train cũ."],
        ["thay đổi ảnh", "Đổi màu, dịch 10%, co giãn 50%, lật ngang và ghép ảnh", "Giúp model gặp nhiều hình dạng hơn."],
        ["close_mosaic", "10", "Không ghép ảnh trong 10 vòng cuối để model ổn định."],
    ])
    add_note(doc, "Không suy đoán từ tên thư mục", "Tên lần train cũ có chữ b16 nhưng args.yaml và model thực tế ghi batch=10. Muốn làm lại theo cấu hình cũ thì dùng 10.", AMBER)
    add_heading(doc, "8.2 Code huấn luyện", 2)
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
    add_heading(doc, "8.3 Đầu ra và cách dùng tiếp", 2)
    add_para(doc, "Dùng weights/best.pt. Lần train hiện tại đạt mAP50 khoảng 0,992 và mAP50-95 khoảng 0,989 trên tập val. Tuy nhiên đây mới là điểm tìm ký tự. Cần chạy cả chương trình để đo tỷ lệ đọc đúng toàn bộ biển số.")
    add_code(doc, r'''
from ultralytics import YOLO
model = YOLO(r"runs\train\plate_characters_rebuild\weights\best.pt")
print(model.names)
''')
    add_para(doc, "Kết quả phải đúng chuỗi 31 lớp ở Giai đoạn 5. Sau đó copy best.pt sang weights và khai báo ở models.characters.")

    # Giai đoạn 7
    add_heading(doc, "9. Giai đoạn 7 — Ghép ba model bằng tệp cấu hình", 1)
    stage_summary(doc, [
        ["Đầu vào", "Ba tệp best.pt từ Giai đoạn 2, 4 và 6."],
        ["Code đọc cấu hình", "pipeline/src/plate_pipeline/config.py và models.py."],
        ["Đầu ra", "Một tệp YAML chứa đường dẫn model và các giá trị dùng khi nhận diện."],
        ["Đầu ra được dùng tiếp", "VideoPlatePipeline và ImagePlatePipeline đọc YAML này để nạp model ở Giai đoạn 8."],
    ])
    add_heading(doc, "9.1 Cấu trúc code cần cho bước này", 2)
    add_code(doc, r'''
pipeline\
├── configs\
│   ├── default.yaml
│   └── botsort_portable.yaml
└── src\plate_pipeline\
    ├── config.py       # đọc và kiểm tra tệp YAML
    ├── models.py       # nạp ba model và kiểm tra tên lớp
    ├── tracking.py     # theo dõi xe qua nhiều khung hình
    ├── plate_reader.py # cắt xe, tìm biển, tìm và ghép ký tự
    ├── aggregation.py  # chọn biển số cuối cùng
    ├── image.py        # chạy một ảnh
    └── pipeline.py     # chạy một video
''')
    add_heading(doc, "9.2 Tệp cấu hình", 2)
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
    add_heading(doc, "9.3 Ý nghĩa các giá trị cần điều chỉnh", 2)
    add_table(doc, ["Giá trị", "Giải thích dễ hiểu"], [
        ["conf", "Độ tin cậy tối thiểu. Tăng lên: ít báo nhầm nhưng có thể bỏ sót. Giảm xuống: tìm được nhiều hơn nhưng dễ báo nhầm."],
        ["iou", "Mức dùng để loại các hình chữ nhật trùng nhau."],
        ["imgsz", "Kích thước ảnh model nhìn thấy. Lớn hơn thường nhìn vật nhỏ tốt hơn nhưng chậm và tốn bộ nhớ hơn."],
        ["frame_stride=1", "Xử lý mọi khung hình. Đặt 2 là xử lý một khung rồi bỏ qua một khung."],
        ["fp16", "Cách tính nhẹ hơn để chạy GPU nhanh và ít tốn bộ nhớ."],
        ["prefetch_frames=8", "Đọc trước tám khung hình để GPU ít phải chờ."],
        ["microbatch_frames=4", "Gom phần ảnh của bốn khung hình trước khi tìm biển và ký tự."],
        ["padding=0.10", "Nới thêm 10% quanh xe hoặc biển để tránh cắt mất mép."],
        ["min_width/min_height", "Bỏ biển quá nhỏ vì không đủ chi tiết để đọc."],
        ["min_character_confidence=0.35", "Bỏ ký tự có độ tin cậy dưới 35%."],
    ])
    add_heading(doc, "9.4 Code nạp và kiểm tra ba model", 2)
    add_code(doc, r'''
config = load_config("configs/default.yaml")
config.validate_files()

models = YoloModelBundle.load(config)
# models.object_model     : tìm phương tiện
# models.plate_model      : tìm biển số
# models.character_model  : tìm ký tự
''')
    add_para(doc, "models.py kiểm tra model phương tiện có bộ lớp được chấp nhận, model biển có đúng một lớp plate hoặc License_Plate và model ký tự có đúng 31 lớp theo đúng thứ tự.")

    # Giai đoạn 8
    add_heading(doc, "10. Giai đoạn 8 — Chạy nhận diện trên ảnh hoặc từng khung hình", 1)
    stage_summary(doc, [
        ["Đầu vào", "Ảnh BGR từ OpenCV, ba model đã nạp và các giá trị trong YAML."],
        ["Code chính", "models.py, tracking.py, plate_reader.py, image.py và pipeline.py."],
        ["Đầu ra", "Danh sách xe, biển số, ký tự và độ tin cậy trong từng ảnh/khung hình."],
        ["Đầu ra được dùng tiếp", "Các lần đọc theo cùng mã xe được chuyển sang Giai đoạn 9 để chọn kết quả cuối."],
    ])
    add_heading(doc, "10.1 Bước 1 — Tìm và theo dõi xe", 2)
    add_para(doc, "Model phương tiện chạy trên toàn ảnh. Dù model có sáu lớp, chương trình chỉ giữ car, motorcycle, bus và truck vì đây là các loại xe được đọc biển số.")
    add_code(doc, r'''
results = object_model.track(
    source=frame,
    persist=True,
    tracker="botsort_portable.yaml",
    imgsz=1280,
    conf=0.25,
    iou=0.70,
    device="0",
)
''')
    add_para(doc, "persist=True giúp cùng một xe giữ cùng một track_id qua nhiều khung hình. Đầu ra của bước này là track_id, loại xe, độ tin cậy và hình chữ nhật [x1, y1, x2, y2].")

    add_heading(doc, "10.2 Bước 2 — Cắt xe và tìm biển số", 2)
    add_para(doc, "Chương trình nới hình chữ nhật xe thêm 10%, giới hạn trong ảnh rồi cắt thành ảnh nhỏ. Các ảnh nhỏ được đưa vào model biển số theo nhóm để GPU xử lý nhanh hơn.")
    add_code(doc, r'''
vehicle_crop = frame[y1:y2, x1:x2]
plate_batches = models.predict_plates(
    vehicle_crops,
    settings=config.plate,
    device=config.runtime.device,
)
''')
    add_para(doc, "Model trả vị trí biển số theo tọa độ của ảnh nhỏ. plate_reader.py cộng thêm vị trí của ảnh xe để đổi nó về tọa độ của khung hình gốc. Biển nhỏ hơn 24×8 pixel hoặc nằm ở vị trí không hợp lý bị bỏ.")

    add_heading(doc, "10.3 Bước 3 — Cắt biển và tìm ký tự", 2)
    add_para(doc, "Hình chữ nhật biển được nới thêm 10% rồi cắt từ ảnh. Model ký tự trả về ký tự, độ tin cậy và hình chữ nhật của từng ký tự.")
    add_code(doc, r'''
plate_crop = frame[plate_y1:plate_y2, plate_x1:plate_x2]
characters = models.predict_characters(
    plate_crops,
    settings=config.characters,
    device=config.runtime.device,
)
''')

    add_heading(doc, "10.4 Bước 4 — Sắp xếp và ghép ký tự", 2)
    add_numbered(doc, [
        "Loại ký tự có độ tin cậy thấp hoặc nằm chồng quá nhiều lên ký tự khác.",
        "Dựa vào vị trí dọc để xác định biển một dòng hay hai dòng.",
        "Sắp xếp từng dòng từ trái sang phải.",
        "Ghép dòng trên trước, dòng dưới sau.",
        "Chuyển thành chữ hoa và bỏ khoảng trắng hoặc dấu phân cách.",
        "Kiểm tra chuỗi có đúng dạng biển số Việt Nam hay không.",
    ])
    add_para(doc, "Đầu ra của một khung hình là một lần đọc gồm track_id, chuỗi ký tự, độ tin cậy trung bình và thông tin chuỗi có đúng dạng hay không.")

    add_heading(doc, "10.5 Chạy thử một ảnh", 2)
    add_code(doc, r'''
cd .
$env:PYTHONPATH = "pipeline\src"

.\.venv\Scripts\python.exe -m plate_pipeline `
  --image "samples\frame.jpg" `
  --output ".\runs" `
  --config "pipeline\configs\default.yaml" `
  --device 0 --save-crops
''')
    add_heading(doc, "10.6 Đầu ra của chế độ ảnh", 2)
    add_code(doc, r'''
runs\<tên-ảnh>_<thời-gian>\
├── annotated.jpg
├── results.json
└── crops\
''')
    add_para(doc, "annotated.jpg dùng để kiểm tra trực quan; results.json dùng cho phần mềm; crops dùng để xem model sai ở bước xe, bước biển hay bước ký tự.")

    # Giai đoạn 9
    add_heading(doc, "11. Giai đoạn 9 — Chọn kết quả tốt nhất trong video", 1)
    stage_summary(doc, [
        ["Đầu vào", "Các lần đọc biển và vị trí xe ở nhiều khung hình, được nhóm theo track_id."],
        ["Code chính", "aggregation.py và pipeline.py."],
        ["Đầu ra", "Một kết quả cuối cho mỗi xe: biển số được chấp nhận hoặc unknown."],
        ["Đầu ra được dùng tiếp", "Dùng để ghi results.json, chọn thumbnail và vẽ video ở Giai đoạn 10."],
    ])
    add_heading(doc, "11.1 Vì sao phải so sánh nhiều khung hình?", 2)
    add_para(doc, "Một xe có thể xuất hiện trong hàng chục khung hình. Có khung hình bị mờ, chói sáng hoặc biển bị che. Vì vậy chương trình không dùng kết quả đầu tiên mà gom tất cả lần đọc của cùng track_id.")
    add_heading(doc, "11.2 Cách chọn", 2)
    add_numbered(doc, [
        "Chuẩn hóa các chuỗi để cùng một biển có cùng cách viết.",
        "Gom các lần đọc có cùng chuỗi thành một nhóm.",
        "Nếu có nhóm đúng dạng biển Việt Nam, bỏ các nhóm sai dạng khỏi vòng chọn.",
        "Cộng độ tin cậy của các lần đọc trong từng nhóm.",
        "Chọn nhóm có tổng điểm cao nhất.",
        "Tính độ tin cậy cuối bằng trung bình các lần đọc của nhóm thắng.",
        "Chỉ chấp nhận nếu chuỗi đúng dạng và độ tin cậy cuối từ 0,35 trở lên; nếu không trả unknown.",
    ])
    add_code(doc, r'''
for observation in observations_of_one_track:
    groups[observation.normalized_text].append(observation)

valid_groups = keep_groups_matching_vietnamese_plate_format(groups)
winner = max(valid_groups, key=sum_character_confidence)

if winner.confidence >= 0.35:
    result = winner.text
else:
    result = "unknown"
''')
    add_heading(doc, "11.3 Code điều phối video", 2)
    add_code(doc, r'''
for frame in video:
    tracks = tracker.update(frame)
    plate_observations = plate_reader.read(frame, tracks)
    aggregator.add_track_detections(tracks)
    aggregator.add_observations(plate_observations)

final_results = aggregator.finalize()
''')
    add_para(doc, "Đầu ra final_results chứa kết quả đã chốt cho từng xe. Nếu cần video có chữ và hình chữ nhật, chương trình đọc video lần thứ hai và vẽ final_results lên các khung hình tương ứng.")

    # Giai đoạn 10
    add_heading(doc, "12. Giai đoạn 10 — Ghi và sử dụng kết quả", 1)
    stage_summary(doc, [
        ["Đầu vào", "Kết quả cuối của từng xe từ Giai đoạn 9."],
        ["Code chính", "schemas.py, video.py, pipeline.py và phần API nếu gửi lên máy chủ."],
        ["Đầu ra", "results.json, performance.json, thumbnail, annotated.jpg hoặc annotated.mp4."],
        ["Được dùng ở đâu", "Phần mềm hiển thị, máy chủ lưu sự kiện, kiểm tra chất lượng và đo tốc độ."],
    ])
    add_heading(doc, "12.1 Chạy một video", 2)
    add_code(doc, r'''
cd .
$env:PYTHONPATH = "pipeline\src"

.\.venv\Scripts\python.exe -m plate_pipeline `
  --input "samples\input.mp4" `
  --output ".\runs" `
  --config "pipeline\configs\default.yaml" `
  --device 0 --save-video --save-crops
''')
    add_heading(doc, "12.2 Cấu trúc đầu ra", 2)
    add_code(doc, r'''
runs\<tên-video>_<thời-gian>\
├── results.json
├── performance.json
├── annotated.mp4
└── crops\
''')
    add_table(doc, ["Tệp", "Nội dung", "Cách dùng"], [
        ["results.json", "Danh sách xe, biển số, thời gian và vị trí", "Gửi cho ứng dụng hoặc máy chủ"],
        ["performance.json", "Thời gian xử lý từng phần và số khung hình mỗi giây", "Tìm phần chạy chậm"],
        ["annotated.mp4", "Video có hình chữ nhật và biển số", "Kiểm tra trực quan; hiện không giữ âm thanh"],
        ["crops", "Ảnh nhỏ của xe và biển", "Tìm nguyên nhân đọc sai"],
    ])
    add_heading(doc, "12.3 Chỉ tìm biển, không đọc ký tự", 2)
    add_code(doc, r'''
.\.venv\Scripts\python.exe -m plate_pipeline `
  --input "samples\input.mp4" `
  --output ".\runs" `
  --config "pipeline\configs\default.yaml" `
  --detect-plates-only
''')
    add_para(doc, "Trong chế độ này model ký tự không được nạp. note có giá trị DETECTED khi tìm thấy biển số.")

    add_heading(doc, "12.4 Nếu gửi kết quả lên máy chủ", 2)
    add_para(doc, "API/process_video_api_gpu.py thực hiện lần lượt: lấy video chờ xử lý, đánh dấu đang xử lý, tải video, chạy ba model, tải thumbnail lên máy chủ, gửi results.json và đánh dấu hoàn thành. Đây là bước sử dụng kết quả, không làm thay đổi cách ba model nhận diện.")
    add_code(doc, r'''
.\.venv\Scripts\python.exe API\process_video_api_gpu.py --dry-run
.\.venv\Scripts\python.exe API\process_video_api_gpu.py --max-videos 1
''')
    add_note(doc, "Bảo mật", "Không để tài khoản và mật khẩu máy chủ trong mã nguồn. Cần chuyển sang biến môi trường hoặc nơi lưu bí mật và đổi lại mật khẩu đã từng được ghi trong project.", RED)

    # Nghiệm thu
    add_heading(doc, "13. Danh sách kiểm tra để xác nhận đã tái tạo thành công", 1)
    add_table(doc, ["Giai đoạn", "Điều kiện đạt"], [
        ["Môi trường", "Ultralytics đúng phiên bản; torch.cuda.is_available() trả True."],
        ["Dữ liệu phương tiện", "Số ảnh và tệp nhãn khớp; data.yaml có đúng sáu lớp; mở mẫu thấy box đúng."],
        ["Model phương tiện", "best.pt mở được; tìm đúng bốn loại xe cần đọc biển."],
        ["Dữ liệu biển số", "2.255 ảnh; 2.998 box; data_runtime.yaml đặt tên lớp plate."],
        ["Model biển số", "best.pt có names={0: 'plate'} hoặc {0: 'License_Plate'}."],
        ["Dữ liệu ký tự", "3.658 JPG; 30.976 box; đúng thứ tự 31 lớp."],
        ["Model ký tự", "best.pt mở được và trả đúng 31 lớp."],
        ["Cấu hình", "Ba đường dẫn model tồn tại; lệnh --dry-run không báo lỗi."],
        ["Ảnh", "Có annotated.jpg, results.json và crop đúng ở cả ba bước."],
        ["Video", "Cùng một xe giữ mã số ổn định; thời gian và vị trí hợp lý; JSON đọc được."],
        ["Biển số", "Ảnh rõ đọc đúng; ảnh không rõ trả unknown; kiểm tra riêng biển một dòng và hai dòng."],
        ["Tốc độ/bộ nhớ", "Không hết bộ nhớ GPU trên video đại diện; performance.json có số liệu."],
    ])

    add_heading(doc, "14. Lỗi thường gặp", 1)
    add_table(doc, ["Hiện tượng", "Nguyên nhân và cách xử lý"], [
        ["Không tìm thấy config_v2.0.json", "dataset-root chưa trỏ đúng thư mục Mapillary gốc."],
        ["Thiếu JSON của ảnh", "Tên ảnh và tệp polygon không giống nhau hoặc giải nén thiếu."],
        ["Cannot hardlink", "Nguồn và đích khác ổ đĩa; đổi sang --image-mode copy."],
        ["Output is not empty", "Tạo một thư mục mới để không trộn với tệp cũ."],
        ["Model classes incompatible", "Kiểm tra tên lớp model biển và đúng thứ tự 31 lớp của model ký tự."],
        ["GPU hết bộ nhớ", "Giảm batch; model phương tiện có thể giảm từ 2 xuống 1."],
        ["Không thấy người/xe đạp trong JSON", "Chương trình chủ động chỉ giữ bốn loại xe có biển số."],
        ["Tìm được biển nhưng không đọc được", "Xem crop biển; kiểm tra kích thước, độ nét và model ký tự."],
        ["Ký tự đúng nhưng ghép sai", "Kiểm tra cách chia một/hai dòng và thứ tự hình chữ nhật ký tự."],
        ["Nhiều unknown", "Xem crop, kiểm tra ngưỡng 0,35 và bổ sung dữ liệu ảnh mờ/chói/nghiêng."],
    ])

    add_heading(doc, "15. Các tệp phải lưu để lần sau có thể làm lại", 1)
    add_table(doc, ["Nhóm", "Tệp cần lưu"], [
        ["Chuyển dữ liệu", r"convert_mapillary_to_yolo_no_group.py"],
        ["Mỗi bộ dữ liệu", "images, labels, data.yaml, classes.txt và tệp thống kê nếu có"],
        ["Mỗi lần huấn luyện", "args.yaml, results.csv, biểu đồ, weights/best.pt và weights/last.pt"],
        ["Mã chạy", r"pipeline\src\plate_pipeline"],
        ["Cấu hình", r"pipeline\configs"],
        ["Model đang sử dụng", r"weights\*.pt"],
        ["Notebook cũ", r"notebooks\*.ipynb"],
    ])
    add_heading(doc, "15.1 Mã kiểm tra của model hiện tại", 2)
    add_para(doc, "SHA-256 giống như dấu vân tay của tệp. Nếu mã thay đổi thì tệp model đã khác.")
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
            raise RuntimeError("Tệp Word bị lỗi cấu trúc")
    reopened = Document(OUTPUT)
    text = "\n".join(p.text for p in reopened.paragraphs)
    required = [
        "1. Hệ thống hoạt động như thế nào?",
        "3. Giai đoạn 1 — Chuyển dữ liệu Mapillary sang YOLO",
        "3.3 Đổi đường viền polygon thành hình chữ nhật",
        "6. Giai đoạn 4 — Huấn luyện model tìm biển số",
        "8. Giai đoạn 6 — Huấn luyện model ký tự",
        "12. Giai đoạn 10 — Ghi và sử dụng kết quả",
    ]
    if not all(item in text for item in required):
        raise RuntimeError("Tài liệu thiếu một phần bắt buộc")
    print(
        f"VALID: {OUTPUT.as_posix()!a} | {OUTPUT.stat().st_size} bytes | "
        f"{len(reopened.paragraphs)} paragraphs | {len(reopened.tables)} tables | "
        f"{len(reopened.inline_shapes)} figures"
    )


if __name__ == "__main__":
    build_document()
