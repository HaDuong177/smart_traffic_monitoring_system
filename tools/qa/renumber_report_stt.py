import os
import re
from pathlib import Path

from docx import Document


REPO_ROOT = Path(__file__).resolve().parents[2]
REPORT = Path(
    os.environ.get(
        "VMS_QA_REPORT", REPO_ROOT / "runs" / "qa" / "report" / "qa-report-rechecked.docx"
    )
)

doc = Document(REPORT)
sequence = 1
for paragraph in doc.paragraphs:
    if not re.fullmatch(r"\d+\.", paragraph.text.strip()):
        continue
    if paragraph.runs:
        paragraph.runs[0].text = f"{sequence}."
        for run in paragraph.runs[1:]:
            run.text = ""
    else:
        paragraph.add_run(f"{sequence}.")
    sequence += 1

doc.save(REPORT)
print(f"Renumbered {sequence - 1} items: {REPORT}")
