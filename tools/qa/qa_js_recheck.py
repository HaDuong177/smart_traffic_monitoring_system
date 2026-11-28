from __future__ import annotations

import json
import os
import time
from datetime import datetime
from pathlib import Path

from selenium import webdriver
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.common.by import By


REPO_ROOT = Path(__file__).resolve().parents[2]
BASE = os.environ.get("VMS_TEST_URL", "https://127.0.0.1/").rstrip("/") + "/"
OUT = Path(
    os.environ.get(
        "VMS_QA_JS_OUTPUT",
        REPO_ROOT / "runs" / "qa" / "audit" / "javascript_recheck.json",
    )
)

PAGES = {
    "WEB-02, WEB-04": "admin/map.php",
    "WEB-05": "admin/video.php?locationfid=1&cameraid=13",
    "WEB-06": "admin/playback.php?locationfid=1&cameraid=13",
    "WEB-07": "admin/image.php?locationfid=1&cameraid=13",
    "WEB-08": "admin/camdetail.php?locationfid=1&cameraid=13",
    "WEB-09": "admin/cameraSos.php?locationfid=1&cameraid=13",
    "WEB-10": "admin/report.php",
    "WEB-10B": "admin/report_week.php",
    "WEB-11": "admin/user.php",
    "WEB-12": "admin/camera.php",
    "WEB-13": "admin/webconfig.php",
    "WEB-14": "admin/system.php",
}


def javascript_errors(logs: list[dict]) -> list[dict]:
    words = ("Uncaught", "SyntaxError", "TypeError", "ReferenceError", "RangeError")
    return [x for x in logs if x.get("level") == "SEVERE" and any(w in x.get("message", "") for w in words)]


options = Options()
for arg in ("--headless=new", "--ignore-certificate-errors", "--window-size=1600,1100"):
    options.add_argument(arg)
options.set_capability("goog:loggingPrefs", {"browser": "ALL"})

driver = webdriver.Chrome(options=options)
results = []
try:
    driver.get(BASE + "login.php")
    driver.find_element(By.ID, "membername").send_keys("admin")
    driver.find_element(By.ID, "memberpass").send_keys(os.environ["VMS_TEST_PASSWORD"])
    driver.find_element(By.CSS_SELECTOR, "button[type=submit]").click()
    time.sleep(2)
    driver.get_log("browser")

    for case_ids, path in PAGES.items():
        driver.get(BASE + path)
        time.sleep(2)
        if case_ids in ("WEB-06", "WEB-07"):
            try:
                field = driver.find_element(By.ID, "datetime")
                field.clear()
                field.send_keys("2026-09-15")
                driver.find_element(By.ID, "Login").click()
                time.sleep(3)
            except Exception:
                pass
        logs = driver.get_log("browser")
        errors = javascript_errors(logs)
        source_lines = driver.page_source.splitlines()
        details = []
        for error in errors:
            message = error["message"]
            line_no = None
            parts = message.rsplit(" ", 2)
            if len(parts) >= 2 and ":" in parts[-2]:
                try:
                    line_no = int(parts[-2].split(":")[-2])
                except (ValueError, IndexError):
                    pass
            details.append({"message": message, "line": line_no})
        results.append({
            "test_cases": case_ids,
            "url": driver.current_url,
            "javascript_error_count": len(errors),
            "errors": details,
            "source_matches": [
                {"line": number, "code": line.strip()}
                for number, line in enumerate(source_lines, 1)
                if "imageid_focus" in line or "addEventListener" in line
            ] if case_ids == "WEB-07" else [],
        })
finally:
    driver.quit()

payload = {"checked_at": datetime.now().astimezone().isoformat(), "pages": results}
OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
print(json.dumps(payload, ensure_ascii=False, indent=2))
