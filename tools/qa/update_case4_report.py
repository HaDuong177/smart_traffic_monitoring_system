import os
from pathlib import Path

from docx import Document


REPO_ROOT = Path(__file__).resolve().parents[2]
REPORT = Path(
    os.environ.get(
        "VMS_QA_REPORT", REPO_ROOT / "runs" / "qa" / "report" / "qa-report-rechecked.docx"
    )
)


def replace_value(paragraph, value: str) -> None:
    if len(paragraph.runs) >= 2:
        paragraph.runs[1].text = value
        for run in paragraph.runs[2:]:
            run.text = ""
    else:
        label = paragraph.text.split(":", 1)[0] + ": "
        paragraph.clear()
        first = paragraph.add_run(label)
        first.bold = True
        paragraph.add_run(value)


doc = Document(REPORT)
paragraphs = doc.paragraphs
case_index = next(i for i, p in enumerate(paragraphs) if p.text.strip() == "4.")

replace_value(
    paragraphs[case_index + 1],
    "Đăng nhập bằng HTTPS, sau đó dùng lại cookie phiên đăng nhập khi truy cập trang quản trị qua HTTP.",
)
replace_value(
    paragraphs[case_index + 2],
    "HTTP phải chuyển sang HTTPS; cookie phiên chỉ được gửi qua HTTPS và không thể bị JavaScript đọc.",
)
replace_value(
    paragraphs[case_index + 3],
    "HTTP không chuyển sang HTTPS và vẫn chấp nhận PHPSESSID của phiên admin. Cookie thiếu Secure và HttpOnly.",
)

note_text = (
    "PHPSESSID là mã đại diện cho phiên đăng nhập. Nếu cookie này bị lộ, người khác có thể gắn nó vào "
    "trình duyệt và dùng lại phiên admin mà không cần biết mật khẩu, cho đến khi phiên hết hạn hoặc bị đăng xuất. "
    "Lỗi này không làm lộ trực tiếp mật khẩu nhưng có thể làm lộ toàn bộ phiên đăng nhập."
)

following = doc.paragraphs[case_index + 5]
if following.text.startswith("Ghi chú:"):
    replace_value(following, note_text)
else:
    note = following.insert_paragraph_before(style="List Bullet")
    label = note.add_run("Ghi chú: ")
    label.bold = True
    note.add_run(note_text)

doc.save(REPORT)
print(REPORT)
