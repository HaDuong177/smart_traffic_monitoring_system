from __future__ import annotations

import json
import os
import re
import sqlite3
import time
from datetime import datetime
from pathlib import Path

import requests
from selenium import webdriver
from selenium.common.exceptions import TimeoutException
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait


REPO_ROOT = Path(__file__).resolve().parents[2]
BASE = os.environ.get("VMS_TEST_URL", "https://127.0.0.1/").rstrip("/") + "/"
USERNAME = os.environ.get("VMS_TEST_USER", "admin")
PASSWORD = os.environ["VMS_TEST_PASSWORD"]
OUT = Path(os.environ.get("VMS_QA_ROOT", REPO_ROOT / "runs" / "qa"))
SHOTS = OUT / "evidence"
OUT.mkdir(parents=True, exist_ok=True)
SHOTS.mkdir(parents=True, exist_ok=True)

RESULTS: list[dict] = []


def record(case_id: str, title: str, status: str, steps: str, expected: str,
           actual: str, images: list[str] | None = None, note: str = "") -> None:
    RESULTS.append({
        "id": case_id,
        "title": title,
        "status": status,
        "steps": steps,
        "expected": expected,
        "actual": actual,
        "images": images or [],
        "note": note,
        "time": datetime.now().astimezone().isoformat(),
    })
    print(case_id, status, actual)


def shot(driver: webdriver.Chrome, name: str) -> str:
    path = SHOTS / f"{name}.png"
    driver.save_screenshot(str(path))
    return path.name


def page_has_server_error(driver: webdriver.Chrome) -> bool:
    body = driver.find_element(By.TAG_NAME, "body").text.lower()
    bad = ("fatal error", "uncaught exception", "warning:", "notice:")
    return any(token in body for token in bad)


def wait_page(driver: webdriver.Chrome, seconds: int = 15) -> None:
    WebDriverWait(driver, seconds).until(
        lambda d: d.execute_script("return document.readyState") == "complete"
    )
    time.sleep(1.2)


def build_driver() -> webdriver.Chrome:
    opts = Options()
    opts.add_argument("--headless=new")
    opts.add_argument("--ignore-certificate-errors")
    opts.add_argument("--allow-insecure-localhost")
    opts.add_argument("--window-size=1440,1050")
    opts.add_argument("--disable-gpu")
    opts.add_argument("--no-first-run")
    opts.add_argument("--no-default-browser-check")
    opts.set_capability("goog:loggingPrefs", {"browser": "ALL"})
    driver = webdriver.Chrome(options=opts)
    driver.set_page_load_timeout(35)
    return driver


def login(driver: webdriver.Chrome, password: str) -> None:
    driver.get(BASE + "login.php")
    wait_page(driver)
    driver.find_element(By.ID, "membername").send_keys(USERNAME)
    driver.find_element(By.ID, "memberpass").send_keys(password)
    driver.find_element(By.CSS_SELECTOR, "button[type=submit]").click()
    time.sleep(2)


def module_case(driver: webdriver.Chrome, case_id: str, title: str, path: str,
                marker: str, image: str, extra_check=None) -> None:
    try:
        driver.get(BASE + path)
        wait_page(driver)
        body = driver.find_element(By.TAG_NAME, "body").text
        ok = marker.lower() in body.lower() and not page_has_server_error(driver)
        extra = ""
        if extra_check is not None:
            extra_ok, extra = extra_check(driver)
            ok = ok and extra_ok
        img = shot(driver, image)
        actual = f"HTTP/UI tải được; có nhãn '{marker}'; không thấy PHP fatal/warning."
        if extra:
            actual += " " + extra
        record(case_id, title, "PASS" if ok else "FAIL",
               f"Đăng nhập Admin; mở {path}; kiểm tra nội dung chính và lỗi render.",
               f"Trang tải thành công, hiển thị {marker}, không có lỗi server trên UI.",
               actual if ok else f"Không đạt đầy đủ điều kiện. URL={driver.current_url}; marker={marker}; {extra}",
               [img])
    except Exception as exc:
        record(case_id, title, "FAIL", f"Mở {path}",
               "Trang tải và sử dụng được.", f"Ngoại lệ trình duyệt: {type(exc).__name__}: {exc}")


def map_search_check(driver: webdriver.Chrome):
    box = driver.find_element(By.ID, "camSearch")
    box.clear()
    box.send_keys("ND0013")
    time.sleep(1)
    visible = [e.text.strip() for e in driver.find_elements(By.CSS_SELECTOR, "label, a, span")
               if e.is_displayed() and e.text.strip()]
    matched = any("ND0013" in x for x in visible)
    return matched, f"Tìm 'ND0013': {'có' if matched else 'không có'} kết quả hiển thị."


def playback_check(driver: webdriver.Chrome):
    controls = driver.find_elements(By.ID, "datetime")
    ajax_named = "aj_getCameraMedia.php" in driver.page_source
    videos = driver.find_elements(By.TAG_NAME, "video")
    advanced = False
    detail = ""
    if videos:
        driver.execute_script("arguments[0].muted=true; arguments[0].play();", videos[0])
        time.sleep(4)
        state = driver.execute_script(
            "return {t:arguments[0].currentTime,ready:arguments[0].readyState,duration:arguments[0].duration};",
            videos[0])
        advanced = state["t"] > 1 and state["ready"] >= 3
        detail = f" Video phát tới {state['t']:.1f}s/{state['duration']:.1f}s, readyState={state['ready']}."
    return bool(controls) and ajax_named and advanced, "Có bộ chọn thời gian và danh sách media." + detail


def image_check(driver: webdriver.Chrome):
    severe = [x for x in driver.get_log("browser")
              if x["level"] == "SEVERE" and "image.php" in x["message"]]
    return not severe, ("Không có lỗi JavaScript." if not severe else
                        f"Phát hiện {len(severe)} lỗi JavaScript trên image.php: " +
                        " | ".join(x["message"].split(" Uncaught ")[-1][:150] for x in severe))


def report_check(driver: webdriver.Chrome):
    rows = len(driver.find_elements(By.CSS_SELECTOR, "table tbody tr"))
    body = driver.find_element(By.TAG_NAME, "body").text
    return rows > 0 and "Tên thiết bị" in body, f"Danh sách thiết bị render được; số dòng bảng quan sát={rows}."


def weekly_report_check(driver: webdriver.Chrome):
    begin = driver.find_element(By.ID, "timebegin").get_attribute("value")
    end = driver.find_element(By.ID, "timeend").get_attribute("value")
    rows = len(driver.find_elements(By.CSS_SELECTOR, "table tbody tr"))
    return bool(begin and end and rows), f"Khoảng {begin} → {end}; số dòng bảng quan sát={rows}."


def user_search_check(driver: webdriver.Chrome):
    field = driver.find_element(By.ID, "membername")
    field.clear()
    field.send_keys("admin")
    driver.find_element(By.ID, "submit").click()
    wait_page(driver)
    body = driver.find_element(By.TAG_NAME, "body").text.lower()
    return "admin" in body, "Lọc username=admin và vẫn thấy bản ghi admin."


def camera_search_check(driver: webdriver.Chrome):
    field = driver.find_element(By.ID, "title")
    field.clear()
    field.send_keys("ND0013")
    driver.find_element(By.ID, "submit").click()
    wait_page(driver)
    body = driver.find_element(By.TAG_NAME, "body").text
    return "ND0013" in body, "Lọc tên thiết bị ND0013 và nhận được kết quả khớp."


def config_read_check(driver: webdriver.Chrome):
    fields = ["w_pagenum", "w_projectcode", "w_projectname", "w_company"]
    values = {x: driver.find_element(By.ID, x).get_attribute("value") for x in fields}
    return all(values.values()), "Đọc được các giá trị cấu hình hiện có (không ghi thay đổi)."


def live_check(driver: webdriver.Chrome):
    source = driver.page_source
    has_stream_code = "wss://" in source and "videofull.php?cameraid=" in source
    videos = driver.find_elements(By.TAG_NAME, "video")
    time.sleep(8)
    state = {}
    if videos:
        state = driver.execute_script(
            "return {src:arguments[0].currentSrc,ready:arguments[0].readyState,network:arguments[0].networkState,t:arguments[0].currentTime};",
            videos[0])
    warnings = [x for x in driver.get_log("browser") if "Mixed Content" in x["message"]]
    playing_or_ready = bool(state.get("src")) and state.get("ready", 0) >= 2
    return has_stream_code and playing_or_ready, (
        f"video state={state}; cảnh báo Mixed Content={len(warnings)}. "
        "Khung live vẫn đen/0:00 nếu readyState=0 và currentSrc rỗng.")


def run_browser_tests() -> None:
    driver = build_driver()
    try:
        # Negative authentication uses a single deliberately invalid attempt.
        login(driver, "__QA_INVALID_ONCE__")
        rejected = "login.php" in driver.current_url and "membername" in driver.page_source
        img = shot(driver, "WEB01_wrong_password")
        record("WEB-01", "Từ chối mật khẩu sai", "PASS" if rejected else "FAIL",
               "Nhập admin với một mật khẩu sai có kiểm soát; bấm Đăng nhập.",
               "Không tạo phiên quản trị; vẫn ở màn hình đăng nhập.",
               f"URL sau thao tác: {driver.current_url}; phiên quản trị={'không được tạo' if rejected else 'đã được tạo ngoài mong đợi'}.", [img])

        login(driver, PASSWORD)
        try:
            WebDriverWait(driver, 15).until(lambda d: "/admin/" in d.current_url)
        except TimeoutException:
            pass
        body = driver.find_element(By.TAG_NAME, "body").text
        ok = "/admin/" in driver.current_url and "admin" in body.lower()
        img = shot(driver, "WEB02_login_success")
        record("WEB-02", "Đăng nhập Admin hợp lệ", "PASS" if ok else "FAIL",
               "Nhập tài khoản được cấp và bấm Đăng nhập.",
               "Mở trang quản trị và hiển thị danh tính admin.",
               f"URL={driver.current_url}; danh tính admin={'có' if 'admin' in body.lower() else 'không'} hiển thị.", [img])

        # Access-control check in an isolated, unauthenticated browser.
        guest = build_driver()
        try:
            guest.get(BASE + "admin/user.php")
            wait_page(guest)
            protected = "login.php" in guest.current_url or "membername" in guest.page_source
            gimg = shot(guest, "WEB03_guest_blocked")
            record("WEB-03", "Chặn truy cập trang quản trị khi chưa đăng nhập",
                   "PASS" if protected else "FAIL",
                   "Mở trực tiếp /admin/user.php bằng phiên trình duyệt mới không có cookie.",
                   "Chuyển về đăng nhập/không lộ danh sách người dùng.",
                   f"URL={guest.current_url}; trang đăng nhập={'có' if protected else 'không'} hiển thị.", [gimg])
        finally:
            guest.quit()

        module_case(driver, "WEB-04", "Bản đồ và tìm camera", "admin/map.php",
                    "Bản đồ", "WEB04_map_search", map_search_check)
        module_case(driver, "WEB-05", "Xem trực tiếp camera", "admin/video.php?locationfid=1&cameraid=13",
                    "Trực tiếp", "WEB05_live", live_check)
        module_case(driver, "WEB-06", "Xem lại video theo camera/thời gian", "admin/playback.php?locationfid=1&cameraid=13",
                    "Xem lại", "WEB06_playback", playback_check)
        module_case(driver, "WEB-07", "Tra cứu hình ảnh", "admin/image.php?locationfid=1&cameraid=13",
                    "Chọn ngày", "WEB07_images", image_check)
        module_case(driver, "WEB-08", "Thông tin tổng hợp camera", "admin/camdetail.php?locationfid=1&cameraid=13",
                    "Tổng hợp", "WEB08_summary")
        module_case(driver, "WEB-09", "Cảnh báo SOS", "admin/cameraSos.php",
                    "Cảnh báo", "WEB09_sos")
        module_case(driver, "WEB-10", "Báo cáo thiết bị", "admin/report.php",
                    "Danh sách thiết bị", "WEB10_report", report_check)
        module_case(driver, "WEB-10B", "Báo cáo số video theo ngày", "admin/report_week.php",
                    "Số lượng hình ảnh", "WEB10B_report_week", weekly_report_check)
        module_case(driver, "WEB-11", "Quản lý người sử dụng và tìm kiếm", "admin/user.php",
                    "Quản lý người sử dụng", "WEB11_users", user_search_check)
        module_case(driver, "WEB-12", "Quản lý thiết bị và tìm kiếm", "admin/camera.php",
                    "Quản lý thiết bị", "WEB12_cameras", camera_search_check)
        module_case(driver, "WEB-13", "Đọc cấu hình web", "admin/webconfig.php",
                    "Cấu hình web", "WEB13_webconfig", config_read_check)
        module_case(driver, "WEB-14", "Trạng thái server", "admin/system.php",
                    "Trạng thái server", "WEB14_system")

        # Logout with the actual menu endpoint, then verify the session no longer reaches admin content.
        driver.get(BASE + "login.php?action=logout")
        wait_page(driver)
        driver.get(BASE + "admin/map.php")
        wait_page(driver)
        logged_out = "login.php" in driver.current_url or "membername" in driver.page_source
        img = shot(driver, "WEB15_logout")
        record("WEB-15", "Đăng xuất kết thúc phiên", "PASS" if logged_out else "FAIL",
               "Mở chức năng Đăng xuất, sau đó truy cập lại /admin/map.php.",
               "Trang quản trị không còn truy cập được bằng phiên cũ.",
               f"Sau logout, URL={driver.current_url}; phiên={'đã hết' if logged_out else 'vẫn còn'}.", [img])

        logs = driver.get_log("browser")
        (OUT / "browser_console.json").write_text(json.dumps(logs, ensure_ascii=False, indent=2), encoding="utf-8")
    finally:
        driver.quit()


def run_http_and_integration_checks() -> None:
    requests.packages.urllib3.disable_warnings()

    try:
        verified = requests.get(BASE, timeout=15, allow_redirects=False)
        tls_ok = verified.status_code < 500
        tls_actual = f"Kết nối HTTPS xác thực chứng thư thành công, HTTP {verified.status_code}."
    except requests.exceptions.SSLError as exc:
        tls_ok = False
        tls_actual = "Xác thực TLS thất bại: certificate không hợp lệ cho host kiểm thử."
    record("WEB-17", "Chứng thư TLS hợp lệ với địa chỉ truy cập", "PASS" if tls_ok else "FAIL",
           "Truy cập HTTPS bằng trust store mặc định, không bỏ qua kiểm tra chứng thư.",
           "Trình duyệt/client xác thực được chứng thư cho host đang truy cập.", tls_actual)

    from urllib.parse import urlsplit, urlunsplit
    parsed_base = urlsplit(BASE)
    plain_url = urlunsplit(("http", parsed_base.netloc, "/", "", ""))
    plain = requests.get(plain_url, timeout=15, allow_redirects=False)
    location = plain.headers.get("Location", "")
    cookie = plain.headers.get("Set-Cookie", "")
    redirects_https = plain.status_code in (301, 302, 307, 308) and location.lower().startswith("https://")
    cookie_lower = cookie.lower()
    flags_ok = all(flag in cookie_lower for flag in ("secure", "httponly", "samesite"))
    transport_ok = redirects_https and flags_ok
    record("WEB-18", "Ép buộc HTTPS và bảo vệ session cookie", "PASS" if transport_ok else "FAIL",
           "Gọi HTTP chưa đăng nhập; kiểm tra redirect HTTPS và các cờ cookie Secure/HttpOnly/SameSite.",
           "HTTP redirect sang HTTPS; cookie phiên có Secure, HttpOnly và SameSite.",
           f"HTTP {plain.status_code}, Location={location or '<không có>'}; "
           f"cookie flags: Secure={('secure' in cookie_lower)}, HttpOnly={('httponly' in cookie_lower)}, "
           f"SameSite={('samesite' in cookie_lower)}.")

    session = requests.Session()
    response = session.post(BASE + "login.php", data={
        "membername": USERNAME, "memberpass": PASSWORD, "action": "login"
    }, verify=False, timeout=20)
    login_ok = "./admin/map.php" in response.text

    paths = [
        "admin/map.php", "admin/video.php", "admin/playback.php", "admin/image.php",
        "admin/camdetail.php", "admin/cameraSos.php", "admin/report.php",
        "admin/report_week.php", "admin/user.php", "admin/zls.php", "admin/camera.php",
        "admin/camuser.php", "admin/location.php", "admin/paramconfig.php",
        "admin/webconfig.php", "admin/system.php", "admin/changepass.php",
    ]
    probes = []
    for path in paths:
        r = session.get(BASE + path, verify=False, timeout=25)
        probes.append({
            "path": path,
            "status": r.status_code,
            "bytes": len(r.content),
            "php_error": bool(re.search(r"fatal error|uncaught exception|warning:", r.text, re.I)),
        })
    ok = login_ok and all(p["status"] == 200 and not p["php_error"] for p in probes)
    record("WEB-16", "HTTP smoke test toàn bộ mô-đun", "PASS" if ok else "FAIL",
           "Dùng cùng phiên đăng nhập gọi 17 endpoint chức năng; kiểm tra HTTP và lỗi PHP hiển thị.",
           "Tất cả endpoint trả HTTP 200, không có Fatal/Warning trong response.",
           f"{sum(p['status']==200 for p in probes)}/{len(probes)} endpoint HTTP 200; "
           f"{sum(not p['php_error'] for p in probes)}/{len(probes)} không có chuỗi lỗi PHP.")
    (OUT / "http_probe.json").write_text(json.dumps(probes, ensure_ascii=False, indent=2), encoding="utf-8")

    # Read-only comparison between the Docking database and the VMS camera catalogue.
    db_path = Path(os.environ.get("VMS_TEST_DB", REPO_ROOT / "data" / "dock.db"))
    with sqlite3.connect(f"file:{db_path}?mode=ro", uri=True) as db:
        docking_devices = [r[0] for r in db.execute("SELECT device_key FROM devices ORDER BY device_key")]
        media = [dict(zip(("file_id", "device_id", "file_name", "file_path", "uploaded"), row))
                 for row in db.execute("SELECT file_id,device_id,file_name,file_path,uploaded FROM manager_file ORDER BY file_id")]
        integrity = db.execute("PRAGMA integrity_check").fetchone()[0]
    camera_html = session.get(BASE + "admin/camera.php", verify=False, timeout=25).text
    exact_matches = [d for d in docking_devices if re.search(rf"\b{re.escape(d)}\b", camera_html)]
    normalized_matches = [d for d in docking_devices if d.startswith("ND") and re.search(rf"\b{re.escape(d[2:])}\b", camera_html)]
    integ = {
        "docking_devices": docking_devices,
        "docking_media": media,
        "sqlite_integrity": integrity,
        "exact_device_matches_in_vms": exact_matches,
        "normalized_device_matches_in_vms": normalized_matches,
    }
    (OUT / "integration_readonly.json").write_text(json.dumps(integ, ensure_ascii=False, indent=2), encoding="utf-8")
    linked = bool(exact_matches)
    record("INT-01", "Đối chiếu danh mục thiết bị Docking ↔ VMS", "PASS" if linked else "FAIL",
           "Đọc read-only device_key trong dock.db và đối chiếu exact-match với danh sách camera VMS.",
           "Có ít nhất một mã thiết bị giống hệt giữa hai hệ thống.",
           f"Docking={docking_devices}; exact-match VMS={exact_matches}; "
           f"match sau khi bỏ tiền tố ND={normalized_matches}. SQLite integrity={integrity}.",
           note="Không coi việc trùng phần số sau khi bỏ tiền tố là liên kết định danh hợp lệ.")

    uploaded_values = [m["uploaded"] for m in media]
    record("INT-02", "Trạng thái upload media từ Docking lên VMS",
           "BLOCKED" if not media or all(v in (None, "", 0) for v in uploaded_values) else "PASS",
           "Đọc read-only trường uploaded của media Docking và tìm cùng media trên VMS.",
           "Media có trạng thái upload thành công và truy xuất được trên VMS.",
           f"Docking có {len(media)} media; uploaded={uploaded_values}. Không có bằng chứng upload thành công để truy vết trên web.",
           note="Không bật/chỉnh Cloud API vì sẽ thay đổi cấu hình vận hành và có thể gửi dữ liệu thật.")

    docking_ui = OUT / "docking_ui.json"
    docking_shot = SHOTS / "INT03_docking_running.png"
    ui = json.loads(docking_ui.read_text(encoding="utf-8")) if docking_ui.exists() else {}
    controls = ui.get("controls", [])
    version = next((c["name"] for c in controls if c.get("id") == "lbVersion"), "")
    slots = len([c for c in controls if c.get("id") == "lblIndex"])
    app_ok = bool(ui.get("responding")) and version == "1.0.1" and slots == 12
    record("INT-03", "Khởi động Docking Software và kiểm tra màn hình đồng bộ",
           "PASS" if app_ok else "FAIL",
           "Khởi động DockingSW.exe; kiểm tra process phản hồi, phiên bản, 12 thẻ thiết bị và thanh trạng thái.",
           "Ứng dụng phản hồi, hiển thị màn hình đồng bộ 12 thẻ và phiên bản 1.0.1.",
           f"Responding={ui.get('responding')}; version={version}; số thẻ={slots}; "
           "không có body camera kết nối tại thời điểm test.",
           [docking_shot.name] if docking_shot.exists() else [])


if __name__ == "__main__":
    run_browser_tests()
    run_http_and_integration_checks()
    (OUT / "results.json").write_text(json.dumps(RESULTS, ensure_ascii=False, indent=2), encoding="utf-8")
    print("RESULT_FILE", OUT / "results.json")
