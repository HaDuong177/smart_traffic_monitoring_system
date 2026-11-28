from __future__ import annotations

import hashlib
import json
import os
import re
from collections import Counter
from pathlib import Path

from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor


REPO_ROOT = Path(__file__).resolve().parents[2]
ROOT = Path(os.environ.get("VMS_QA_ROOT", REPO_ROOT / "runs" / "qa"))
EVIDENCE = ROOT / "evidence"
RESULTS = ROOT / "results_rechecked.json"
TEMPLATE = Path(
    os.environ.get(
        "VMS_QA_TEMPLATE", REPO_ROOT / "docs" / "Test Docking Software.docx"
    )
)
OUTPUT = Path(
    os.environ.get("VMS_QA_REPORT", ROOT / "report" / "qa-report-rechecked.docx")
)


CASE_TEXT = {
    "WEB-01": {
        "steps": "Đăng nhập bằng mật khẩu sai rồi mở trang quản lý người dùng.",
        "expected": "Không đăng nhập được và bị chuyển về trang đăng nhập.",
        "actual": "Hệ thống chuyển về trang đăng nhập, không hiển thị danh sách người dùng.",
    },
    "WEB-02": {
        "steps": "Đăng nhập bằng tài khoản admin.",
        "expected": "Vào được trang quản trị.",
        "actual": "Đăng nhập thành công, menu quản trị và phiên đăng nhập hoạt động bình thường.",
    },
    "WEB-03": {
        "steps": "Mở thẳng trang quản lý người dùng khi chưa đăng nhập.",
        "expected": "Hệ thống chuyển về trang đăng nhập.",
        "actual": "Đã chuyển về trang đăng nhập và không làm lộ dữ liệu người dùng.",
    },
    "WEB-04": {
        "steps": "Tìm camera ND0013 trên trang Bản đồ.",
        "expected": "Chỉ hiển thị camera ND0013.",
        "actual": "Kết quả chỉ có camera ND0013.",
    },
    "WEB-05": {
        "steps": "Mở camera ND0013 và chờ tải video trực tiếp.",
        "expected": "Video hiển thị và phát bình thường.",
        "actual": "Không có hình. Media server báo “stream not found”.",
        "note": "Camera đang báo Online nhưng không có luồng phát. Trang HTTPS cũng gọi nội dung HTTP.",
    },
    "WEB-06": {
        "steps": "Tìm video của ND0013 ngày 15/09/2026 và bấm phát.",
        "expected": "Video đúng ngày và phát được.",
        "actual": "Video 1280×720 phát bình thường; thời gian chạy từ 2,3 lên 7,2 giây.",
        "note": "Video phát được nhưng vẫn tải qua HTTP trên trang HTTPS.",
    },
    "WEB-07": {
        "steps": "Tìm ảnh của ND0013 ngày 15/09/2026.",
        "expected": "Ảnh đúng ngày được hiển thị.",
        "actual": "Không có ảnh. Trang image.php có 2 lỗi JavaScript, xuất hiện cả trước và sau khi tìm kiếm.",
        "note": "Dòng 1193: biến imageid_focus bị để trống. Dòng 1321: code gắn sự kiện cho imgbar nhưng phần tử này không tồn tại.",
    },
    "WEB-08": {
        "steps": "Lọc dữ liệu tổng hợp của ND0013 theo ngày 15/09/2026.",
        "expected": "Các dòng kết quả đúng ngày đã chọn.",
        "actual": "Có 20 dòng, tất cả đều đúng ngày 15/09/2026.",
    },
    "WEB-09": {
        "steps": "Mở danh sách cảnh báo SOS của ND0013.",
        "expected": "Chỉ hiển thị cảnh báo của ND0013.",
        "actual": "Có 8 dòng, tất cả đều thuộc ND0013.",
    },
    "WEB-10": {
        "steps": "Tìm ND0013 trong Báo cáo thiết bị.",
        "expected": "Chỉ có một dòng của ND0013.",
        "actual": "Hiển thị đúng một dòng: ND0013, NVR2, trạng thái Online.",
    },
    "WEB-10B": {
        "steps": "Lọc báo cáo theo ngày của ND0013 từ 09–15/09/2026.",
        "expected": "Hiển thị đúng thiết bị và khoảng ngày đã chọn.",
        "actual": "Hiển thị đúng một dòng ND0013 và đủ các ngày 09–15/09/2026.",
        "note": "Tên chưa thống nhất: menu ghi “số video”, tiêu đề trang ghi “số lượng hình ảnh”.",
    },
    "WEB-11": {
        "steps": "Tìm user admin, sau đó tìm một tên không tồn tại.",
        "expected": "Tìm admin ra đúng một dòng; tên không tồn tại trả về rỗng.",
        "actual": "Cả hai trường hợp đều cho kết quả đúng.",
    },
    "WEB-12": {
        "steps": "Tìm camera ND0013, sau đó tìm một mã không tồn tại.",
        "expected": "Tìm ND0013 ra đúng một dòng; mã không tồn tại trả về rỗng.",
        "actual": "Cả hai trường hợp đều cho kết quả đúng.",
    },
    "WEB-13": {
        "steps": "Mở trang Cấu hình web bằng tài khoản admin.",
        "expected": "Trang tải được và không có lỗi hệ thống.",
        "actual": "Trang hiển thị bình thường, không thấy lỗi PHP.",
    },
    "WEB-14": {
        "steps": "Mở trang Trạng thái server và chờ số liệu tải xong.",
        "expected": "Hiển thị hostname, uptime, RAM, CPU và ổ đĩa.",
        "actual": "Các thông số đều hiển thị: RAM 40%, CPU 5%, ổ đĩa 60%.",
    },
    "WEB-15": {
        "steps": "Đăng xuất rồi mở lại trang quản lý người dùng.",
        "expected": "Phiên kết thúc và hệ thống yêu cầu đăng nhập lại.",
        "actual": "Hệ thống chuyển về trang đăng nhập, không hiển thị dữ liệu người dùng.",
    },
    "WEB-16": {
        "steps": "Mở lần lượt 17 trang chức năng trong cùng một phiên đăng nhập.",
        "expected": "Tất cả trang tải đúng, không có lỗi server.",
        "actual": "17/17 trang tải thành công và đúng nội dung.",
    },
    "WEB-17": {
        "steps": "Truy cập HTTPS với chế độ kiểm tra chứng thư mặc định.",
        "expected": "Trình duyệt chấp nhận chứng thư.",
        "actual": "Chứng thư bị từ chối vì không hợp lệ cho host kiểm thử.",
    },
    "WEB-18": {
        "steps": "Đăng nhập qua HTTPS, sau đó mở trang quản lý người dùng bằng HTTP.",
        "expected": "Phiên HTTPS không bị gửi qua kết nối HTTP.",
        "actual": "HTTP vẫn giữ nguyên quyền admin. Cookie thiếu Secure và HttpOnly; SameSite ở mức Lax.",
    },
    "INT-01": {
        "steps": "Đối chiếu thiết bị và tài khoản giữa Docking Software với VMS.",
        "expected": "Mã thiết bị, stream và quyền camera khớp nhau.",
        "actual": "ND0008 khớp camera/stream trên VMS; user testh03 có quyền với camera 0008.",
        "note": "Mới xác nhận cấu hình; chưa xác nhận việc tải video lên VMS.",
    },
    "INT-02": {
        "steps": "Chạy EXE mới, quay video mới trên ND0008, cắm lại camera rồi kiểm tra upload.",
        "expected": "Video được sao chép vào Docking, tự tải lên VMS và xem lại được trên web.",
        "actual": "EXE mới sao chép và tải video lên VMS thành công; video phát được trên trang Xem lại.",
        "note": "Trước khi cập nhật EXE, Docking không lưu mật khẩu nên không upload. Bản mới đã sửa lỗi và test lại PASS.",
    },
    "INT-03": {
        "steps": "Khởi động Docking Software và kiểm tra màn hình đồng bộ.",
        "expected": "Phần mềm chạy ổn định và hiển thị đủ thiết bị.",
        "actual": "Phần mềm phản hồi bình thường, phiên bản 1.0.1 và hiển thị 12 ô thiết bị.",
    },
}


def clear_document(doc: Document) -> None:
    body = doc._element.body
    for child in list(body):
        if child.tag != qn("w:sectPr"):
            body.remove(child)


def set_cell_shading(cell, fill: str) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    shd = tc_pr.find(qn("w:shd"))
    if shd is None:
        shd = OxmlElement("w:shd")
        tc_pr.append(shd)
    shd.set(qn("w:fill"), fill)


def set_cell_text(cell, text: str, bold: bool = False, color: RGBColor | None = None,
                  size: float = 8.5) -> None:
    cell.text = ""
    p = cell.paragraphs[0]
    r = p.add_run(text)
    r.bold = bold
    r.font.size = Pt(size)
    if color:
        r.font.color.rgb = color
    cell.vertical_alignment = 1


def status_color(status: str) -> RGBColor:
    return {
        "PASS": RGBColor(0x00, 0x80, 0x00),
        "FAIL": RGBColor(0xC0, 0x00, 0x00),
        "BLOCKED": RGBColor(0xC6, 0x59, 0x11),
    }.get(status, RGBColor(0x00, 0x00, 0x00))


def add_labeled_bullet(doc: Document, label: str, value: str, status: str | None = None) -> None:
    p = doc.add_paragraph(style="List Bullet")
    p.paragraph_format.space_before = Pt(0)
    p.paragraph_format.space_after = Pt(2)
    a = p.add_run(label + ": ")
    a.bold = True
    b = p.add_run(value)
    if status:
        b.bold = True
        b.font.color.rgb = status_color(status)


def natural_key(item: dict) -> tuple:
    case_id = item["id"]
    prefix = 0 if case_id.startswith("WEB") else 1
    numbers = re.findall(r"\d+", case_id)
    suffix = case_id.split("-")[-1]
    return (prefix, int(numbers[0]) if numbers else 999, suffix)


def add_summary_table(doc: Document, counts: Counter, total: int) -> None:
    table = doc.add_table(rows=2, cols=4)
    table.style = "Table Grid"
    headers = ["Tổng bài test", "PASS", "FAIL", "BLOCKED"]
    vals = [str(total), str(counts["PASS"]), str(counts["FAIL"]), str(counts["BLOCKED"])]
    for i, text in enumerate(headers):
        set_cell_text(table.rows[0].cells[i], text, True, RGBColor(0xFF, 0xFF, 0xFF), 10)
        set_cell_shading(table.rows[0].cells[i], "548235")
    for i, text in enumerate(vals):
        color = None if i == 0 else status_color(headers[i])
        set_cell_text(table.rows[1].cells[i], text, True, color, 11)
        table.rows[1].cells[i].paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.CENTER


def add_plan_table(doc: Document, results: list[dict]) -> None:
    table = doc.add_table(rows=1, cols=4)
    table.style = "Table Grid"
    for i, text in enumerate(["ID", "Test case", "Phạm vi / kiểu kiểm thử", "Kết quả"]):
        set_cell_text(table.rows[0].cells[i], text, True, RGBColor(0xFF, 0xFF, 0xFF), 9)
        set_cell_shading(table.rows[0].cells[i], "548235")
    for item in results:
        row = table.add_row().cells
        if item["id"].startswith("INT"):
            scope = "Tích hợp Docking ↔ VMS"
        elif item["id"] in {"WEB-01", "WEB-02", "WEB-03", "WEB-15"}:
            scope = "Authentication / session"
        elif item["id"] in {"WEB-17", "WEB-18"}:
            scope = "Security / transport"
        elif item["id"] == "WEB-16":
            scope = "HTTP smoke / compatibility"
        else:
            scope = "Functional UI"
        set_cell_text(row[0], item["id"], True)
        set_cell_text(row[1], item["title"])
        set_cell_text(row[2], scope)
        set_cell_text(row[3], item["status"], True, status_color(item["status"]))


def add_deferred_table(doc: Document) -> None:
    rows = [
        ("1", "Thêm, sửa, xóa người dùng", "Chưa chạy", "Cần môi trường test riêng."),
        ("2", "Thêm, sửa, xóa NVR", "Chưa chạy", "Cần NVR thử nghiệm."),
        ("3", "Thêm, sửa, xóa camera", "Chưa chạy", "Có thể ảnh hưởng camera đang hoạt động."),
        ("4", "Thêm, sửa, xóa địa chỉ", "Chưa chạy", "Cần dữ liệu test riêng."),
        ("5", "Phân quyền camera", "Chưa chạy", "Cần tài khoản và camera test."),
        ("6", "Đổi mật khẩu", "Chưa chạy", "Không thay đổi mật khẩu admin đang dùng."),
        ("7", "Đồng bộ nhiều camera cùng lúc", "Chưa chạy được", "Không có đủ hai thiết bị."),
        ("8", "Thử mất mạng và tải lại", "Chưa chạy", "Cần môi trường mạng riêng."),
    ]
    table = doc.add_table(rows=1, cols=4)
    table.style = "Table Grid"
    for i, text in enumerate(["STT", "Test case bổ sung", "Trạng thái", "Lý do"]):
        set_cell_text(table.rows[0].cells[i], text, True, RGBColor(0xFF, 0xFF, 0xFF), 9)
        set_cell_shading(table.rows[0].cells[i], "7F6000")
    for item in rows:
        cells = table.add_row().cells
        for i, value in enumerate(item):
            set_cell_text(cells[i], value, i == 0)


def add_case_detail(doc: Document, item: dict, sequence: int, result_text: str | None = None) -> None:
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(8)
    p.paragraph_format.space_after = Pt(4)
    r = p.add_run(f"STT {sequence}")
    r.bold = True
    r.font.size = Pt(12)
    add_labeled_bullet(doc, "Thực hiện", item["steps"])
    add_labeled_bullet(doc, "Mong đợi", item["expected"])
    add_labeled_bullet(doc, "Thực tế", item["actual"])
    shown_result = result_text or item["status"]
    add_labeled_bullet(doc, "Kết quả", shown_result, item["status"])
    if item.get("note"):
        add_labeled_bullet(doc, "Ghi chú", item["note"])
    for image_name in item.get("images", []):
        image_path = EVIDENCE / image_name
        if not image_path.exists():
            continue
        cap = doc.add_paragraph("Ảnh minh chứng")
        cap.alignment = WD_ALIGN_PARAGRAPH.CENTER
        cap.runs[0].italic = True
        cap.runs[0].font.size = Pt(8)
        pic = doc.add_paragraph()
        pic.alignment = WD_ALIGN_PARAGRAPH.CENTER
        pic.add_run().add_picture(str(image_path), width=Inches(6.4))


def main() -> None:
    results = sorted(json.loads(RESULTS.read_text(encoding="utf-8")), key=natural_key)
    results = [item for item in results if item["id"] != "INT-03"]
    for item in results:
        item.update(CASE_TEXT[item["id"]])
        item.pop("audit_note", None)
    counts = Counter(r["status"] for r in results)
    doc = Document(str(TEMPLATE))
    clear_document(doc)

    styles = doc.styles
    styles["Normal"].font.name = "Arial"
    styles["Normal"].font.size = Pt(10.5)
    for style_name in ("Heading 1", "Heading 2", "Body Text", "List Bullet"):
        if style_name in styles:
            styles[style_name].font.name = "Arial"

    title = doc.add_paragraph()
    title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = title.add_run("TEST WEB VMS & DOCKING SOFTWARE")
    run.bold = True
    run.font.size = Pt(20)
    indexed = list(enumerate(results, 1))
    failed = [(index, item) for index, item in indexed if item["status"] == "FAIL"]
    passed = [(index, item) for index, item in indexed
              if item["status"] == "PASS" and item["id"] != "INT-02"]
    resolved_21 = next((pair for pair in indexed if pair[1]["id"] == "INT-02"), None)

    doc.add_heading("I. Test case FAIL", level=1)
    sequence = 1
    for _, item in failed:
        add_case_detail(doc, item, sequence)
        sequence += 1
    if resolved_21:
        _, item = resolved_21
        add_case_detail(doc, item, sequence, "PASS (đã sửa)")
        sequence += 1

    doc.add_heading("II. Test case PASS", level=1)
    for _, item in passed:
        add_case_detail(doc, item, sequence)
        sequence += 1

    # Save through python-docx only. Rewriting the package relationship stream after
    # save is avoided because Microsoft Word validates that stream more strictly.
    doc.save(str(OUTPUT))

    hash_lines = []
    for path in sorted(EVIDENCE.glob("*.png")):
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        hash_lines.append(f"{digest}  evidence/{path.name}")
    (ROOT / "SHA256SUMS.txt").write_text("\n".join(hash_lines) + "\n", encoding="utf-8")
    print(OUTPUT)


if __name__ == "__main__":
    main()
