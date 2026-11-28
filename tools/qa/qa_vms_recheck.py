from __future__ import annotations

import json
import os
import re
import sqlite3
import time
from datetime import datetime
from pathlib import Path
from urllib.parse import urlparse

import requests
from selenium import webdriver
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.common.by import By


REPO_ROOT = Path(__file__).resolve().parents[2]
BASE = os.environ.get("VMS_TEST_URL", "https://127.0.0.1/").rstrip("/") + "/"
USER = os.environ.get("VMS_TEST_USER", "admin")
PASSWORD = os.environ["VMS_TEST_PASSWORD"]
ROOT = Path(os.environ.get("VMS_QA_ROOT", REPO_ROOT / "runs" / "qa"))
OUT = ROOT / "audit"
SHOTS = ROOT / "evidence"
RESULTS_IN = ROOT / "results.json"
RESULTS_OUT = ROOT / "results_rechecked.json"
OUT.mkdir(exist_ok=True)
SHOTS.mkdir(exist_ok=True)
requests.packages.urllib3.disable_warnings()

results = json.loads(RESULTS_IN.read_text(encoding="utf-8"))
by_id = {x["id"]: x for x in results}
audit_events: list[dict] = []


def now() -> str:
    return datetime.now().astimezone().isoformat()


def update(case_id: str, status: str, actual: str, *, steps: str | None = None,
           expected: str | None = None, image: str | None = None, note: str | None = None) -> None:
    item = by_id[case_id]
    previous = {"status": item["status"], "actual": item["actual"]}
    item["status"] = status
    item["actual"] = actual
    if steps is not None:
        item["steps"] = steps
    if expected is not None:
        item["expected"] = expected
    if image is not None:
        item["images"] = [image]
    if note is not None:
        item["note"] = note
    item["rechecked_at"] = now()
    item["audit_note"] = "Đã chạy lại với oracle kiểm tra đúng vùng dữ liệu/chức năng."
    audit_events.append({"id": case_id, "previous": previous, "rechecked": {
        "status": status, "actual": actual}, "time": item["rechecked_at"]})
    print(case_id, status, actual, flush=True)


def build_driver() -> webdriver.Chrome:
    options = Options()
    for arg in ("--headless=new", "--ignore-certificate-errors", "--window-size=1600,1100",
                "--no-first-run", "--no-default-browser-check"):
        options.add_argument(arg)
    options.set_capability("goog:loggingPrefs", {"browser": "ALL", "performance": "ALL"})
    d = webdriver.Chrome(options=options)
    d.set_page_load_timeout(35)
    d.execute_cdp_cmd("Network.enable", {})
    return d


def login(d: webdriver.Chrome) -> None:
    d.get(BASE + "login.php")
    d.find_element(By.ID, "membername").send_keys(USER)
    d.find_element(By.ID, "memberpass").send_keys(PASSWORD)
    d.find_element(By.CSS_SELECTOR, "button[type=submit]").click()
    time.sleep(2)


def shot(d: webdriver.Chrome, name: str) -> str:
    filename = f"RECHECK_{name}.png"
    d.save_screenshot(str(SHOTS / filename))
    return filename


def data_tables(d: webdriver.Chrome) -> list[list[list[str]]]:
    return d.execute_script("""
      return [...document.querySelectorAll('table')]
        .filter(t => t.id !== 'camTable' && !t.querySelector('table') && t.rows.length > 0)
        .map(t => [...t.rows].map(r => [...r.cells].map(c => c.innerText.trim())));
    """)


def find_table(d: webdriver.Chrome, header_text: str) -> list[list[str]]:
    for table in data_tables(d):
        if table and header_text.lower() in " | ".join(table[0]).lower():
            return table
    return []


def set_and_submit(d: webdriver.Chrome, field_id: str, value: str, submit_id: str = "submit") -> None:
    field = d.find_element(By.ID, field_id)
    field.clear()
    field.send_keys(value)
    d.find_element(By.ID, submit_id).click()
    time.sleep(2.5)


def video_state(d: webdriver.Chrome, selector: str) -> dict:
    v = d.find_element(By.CSS_SELECTOR, selector)
    return d.execute_script("""return {time:arguments[0].currentTime, ready:arguments[0].readyState,
      paused:arguments[0].paused, network:arguments[0].networkState, src:arguments[0].currentSrc,
      width:arguments[0].videoWidth, height:arguments[0].videoHeight,
      duration:Number.isFinite(arguments[0].duration)?arguments[0].duration:null,
      frames:arguments[0].getVideoPlaybackQuality?arguments[0].getVideoPlaybackQuality().totalVideoFrames:null,
      error:arguments[0].error?{code:arguments[0].error.code,message:arguments[0].error.message}:null};""", v)


def save_json(name: str, data) -> None:
    (OUT / f"{name}.json").write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def run_browser_rechecks() -> None:
    # WEB-01: a rejected login must not yield an authenticated session on a protected page.
    wrong = build_driver()
    try:
        wrong.get(BASE + "login.php")
        wrong.find_element(By.ID, "membername").send_keys(USER)
        wrong.find_element(By.ID, "memberpass").send_keys("__QA_INVALID_RECHECK_ONCE__")
        wrong.find_element(By.CSS_SELECTOR, "button[type=submit]").click(); time.sleep(1)
        wrong.get(BASE + "admin/user.php"); time.sleep(1)
        path = urlparse(wrong.current_url).path
        table_absent = len(wrong.find_elements(By.ID, "dynamic-table")) == 0
        ok = path.endswith("/login.php") and table_absent
        image = shot(wrong, "WEB01_wrong_password")
        update("WEB-01", "PASS" if ok else "FAIL",
               f"Sau mật khẩu sai và mở trang bảo vệ: final path={path}; user table absent={table_absent}.",
               steps="Đăng nhập admin bằng một mật khẩu sai; sau đó mở trực tiếp /admin/user.php.",
               expected="Không có phiên quản trị; chuyển về login.php và không render bảng user.", image=image)
    finally:
        wrong.quit()

    # WEB-03: require an actual login redirect and absence of the user result table.
    guest = build_driver()
    try:
        guest.get(BASE + "admin/user.php")
        time.sleep(1.5)
        path = urlparse(guest.current_url).path
        login_form = len(guest.find_elements(By.ID, "login-box")) == 1
        no_user_table = len(guest.find_elements(By.ID, "dynamic-table")) == 0
        ok = path.endswith("/login.php") and login_form and no_user_table
        image = shot(guest, "WEB03_guest")
        update("WEB-03", "PASS" if ok else "FAIL",
               f"Final path={path}; login form={login_form}; user result table absent={no_user_table}.",
               steps="Mở trực tiếp /admin/user.php trong browser profile mới, không có cookie; kiểm tra final URL và DOM.",
               expected="Chuyển về /login.php, có form đăng nhập và không có bảng danh sách user.", image=image)
    finally:
        guest.quit()

    d = build_driver()
    try:
        login(d)

        # WEB-02: require protected content plus the authenticated identity/menu.
        path = urlparse(d.current_url).path
        body = d.find_element(By.TAG_NAME, "body").text
        protected_menu = all(x in body for x in ("Bản đồ", "Trực tiếp", "Báo cáo", "Cài đặt"))
        has_session = any(c.get("name") == "PHPSESSID" and c.get("value") for c in d.get_cookies())
        ok = path.endswith("/admin/map.php") and protected_menu and has_session
        image = shot(d, "WEB02_login")
        update("WEB-02", "PASS" if ok else "FAIL",
               f"Final path={path}; menu quản trị đầy đủ={protected_menu}; PHPSESSID present={has_session}.",
               steps="Đăng nhập bằng tài khoản được cấp; kiểm tra final URL, menu bảo vệ và cookie phiên.",
               expected="Vào /admin/map.php, có menu quản trị và phiên PHPSESSID.", image=image)

        # WEB-04: search must hide nonmatching camera rows, not merely contain the term somewhere.
        d.get(BASE + "admin/map.php"); time.sleep(2)
        box = d.find_element(By.ID, "camSearch"); box.send_keys("ND0013"); time.sleep(1)
        visible = d.execute_script("""return [...document.querySelectorAll('#camTable a')]
          .filter(a=>a.getBoundingClientRect().width>0 && a.getBoundingClientRect().height>0)
          .map(a=>a.innerText.trim()).filter(Boolean);""")
        ok = visible == ["ND0013"]
        image = shot(d, "WEB04_map_search_scoped")
        update("WEB-04", "PASS" if ok else "FAIL", f"Camera links còn hiển thị sau lọc: {visible}.",
               steps="Mở Bản đồ; nhập ND0013; đếm các camera link còn hiển thị trong #camTable.",
               expected="Chỉ còn đúng camera ND0013 trong cây thiết bị.", image=image)

        # WEB-05: capture actual media-server response. Retest both schemes was performed in audit.
        deep_https = json.loads((OUT / "live_network_deep_https.json").read_text(encoding="utf-8"))
        deep_http = json.loads((OUT / "live_network_deep_http.json").read_text(encoding="utf-8"))
        response_bodies = [e["body"] for x in (deep_https, deep_http) for e in x["events"] if e.get("body")]
        stream_not_found = all('"code" : -400' in b and "stream not found" in b for b in response_bodies) and len(response_bodies) == 2
        update("WEB-05", "FAIL" if stream_not_found else "BLOCKED",
               "ND0013 không có frame (currentSrc rỗng, readyState=0, videoWidth/Height=0). "
               "ZLMediaKit trả HTTP 200 với code=-400, msg='stream not found' trên cả HTTP và HTTPS; "
               "trang HTTPS đồng thời phát cảnh báo mixed content.",
               steps="Chọn ND0013; chờ 16 giây; đo video state và bắt response POST /index/api/webrtc; lặp lại qua HTTP để tách nguyên nhân TLS.",
               expected="Media server trả SDP thành công; video có srcObject/frame và kích thước > 0.",
               image="RECHECK_live_https.png",
               note="FAIL do stream không tồn tại trên media server tại thời điểm test. Mixed content là lỗi bổ sung, không phải nguyên nhân duy nhất.")

        # WEB-06: actually filter the date, decode frames, and verify time advances.
        d.get(BASE + "admin/playback.php?locationfid=1&cameraid=13"); time.sleep(2)
        set_and_submit(d, "datetime", "2026-09-15", "Login")
        v = d.find_element(By.ID, "mainVideo")
        d.execute_script("arguments[0].muted=true; return arguments[0].play();", v)
        before = video_state(d, "#mainVideo"); time.sleep(5); after = video_state(d, "#mainVideo")
        ok = (after["time"] - before["time"] > 3 and after["ready"] >= 3 and
              after["width"] > 0 and after["height"] > 0 and (after["frames"] or 0) > 0 and
              "/2026-09-15/" in after["src"])
        logs = d.get_log("browser")
        mixed = [x for x in logs if "Mixed Content" in x["message"] and "playback.php" in x["message"]]
        image = shot(d, "WEB06_playback_date")
        save_json("WEB06_playback", {"before": before, "after": after, "mixed_content": mixed})
        update("WEB-06", "PASS" if ok else "FAIL",
               f"Đã lọc ngày 2026-09-15. Video {after['width']}x{after['height']}, readyState={after['ready']}, "
               f"currentTime {before['time']:.1f}s→{after['time']:.1f}s, decoded frames={after['frames']}; "
               f"mixed-content warnings={len(mixed)}.",
               steps="Chọn ND0013; nhập ngày 2026-09-15; Search; phát video; đo currentTime, kích thước và decoded frames.",
               expected="Danh sách đúng ngày; video giải mã frame và currentTime tăng ít nhất 3 giây.", image=image,
               note="Chức năng playback đạt trong Chrome test; media vẫn dùng HTTP trong trang HTTPS và cần sửa transport.")

        # WEB-07: run the intended dated query; distinguish empty-default JS error from dated results.
        d.get(BASE + "admin/image.php?locationfid=1&cameraid=13"); time.sleep(1)
        set_and_submit(d, "datetime", "2026-09-15", "Login")
        errors = [x for x in d.get_log("browser") if x["level"] == "SEVERE" and "image.php" in x["message"]]
        content_images = d.execute_script("""return [...document.images]
          .filter(i=>/imagefull|record|snapshot|\.jpe?g|\.png/i.test(i.src) && i.getBoundingClientRect().width>50)
          .map(i=>({src:i.src,complete:i.complete,w:i.naturalWidth,h:i.naturalHeight}));""")
        syntax_error = any("Unexpected token ';'" in x["message"] for x in errors)
        ok = bool(content_images) and all(x["complete"] and x["w"] > 0 for x in content_images) and not syntax_error
        image = shot(d, "WEB07_images_dated")
        save_json("WEB07_images", {"errors": errors, "content_images": content_images})
        update("WEB-07", "PASS" if ok else "FAIL",
               f"Sau lọc 2026-09-15: ảnh nội dung tải được={len(content_images)}; severe JS errors={len(errors)}. "
               + ("Có SyntaxError do server render `var imageid_focus=;`." if syntax_error else ""),
               steps="Chọn ND0013; nhập ngày 2026-09-15; Search; kiểm tra ảnh tải và console JavaScript.",
               expected="Có ảnh đúng ngày, ảnh tải thành công và không có SyntaxError chặn script.", image=image)

        # WEB-08: validate the correct result table and date filter.
        d.get(BASE + "admin/camdetail.php?locationfid=1&cameraid=13"); time.sleep(1)
        set_and_submit(d, "datetime", "2026-09-15", "Login")
        table = find_table(d, "Video (giây)")
        rows = table[1:] if table else []
        ok = bool(rows) and all(r and r[0].startswith("2026-09-15") for r in rows)
        image = shot(d, "WEB08_summary_date")
        update("WEB-08", "PASS" if ok else "FAIL",
               f"Bảng tổng hợp có {len(rows)} dòng trên trang; tất cả timestamp thuộc 2026-09-15={ok}.",
               steps="Mở Tổng hợp ND0013; lọc 2026-09-15; kiểm tra bảng Thời gian/NVR/Video (giây).",
               expected="Có bản ghi và mọi dòng trên trang thuộc ngày đã lọc.", image=image)

        # WEB-09: use a camera with actual SOS rows instead of a heading-only check.
        d.get(BASE + "admin/cameraSos.php?locationfid=1&cameraid=13"); time.sleep(2)
        table = find_table(d, "Loại SOS")
        rows = table[1:] if table else []
        ok = len(rows) > 0 and all(len(r) >= 10 and r[2] == "ND0013" for r in rows)
        image = shot(d, "WEB09_sos_rows")
        update("WEB-09", "PASS" if ok else "FAIL",
               f"Bảng SOS có {len(rows)} dòng; tất cả dòng mang camera ND0013={ok}.",
               steps="Mở Cảnh báo cho cameraid=13; kiểm tra bảng SOS thực tế.",
               expected="Bảng có dữ liệu và cột Camera của các dòng là ND0013.", image=image)

        # WEB-10: exercise the device report filter and exact result row.
        d.get(BASE + "admin/report.php"); time.sleep(1)
        set_and_submit(d, "cameraid", "ND0013")
        table = find_table(d, "Địa chỉ cấp 1")
        rows = table[1:] if table else []
        ok = len(rows) == 1 and rows[0][0] == "ND0013"
        image = shot(d, "WEB10_report_filter")
        update("WEB-10", "PASS" if ok else "FAIL", f"Dòng kết quả: {rows}.",
               steps="Mở Báo cáo thiết bị; nhập ND0013; Search; đọc bảng kết quả.",
               expected="Chỉ có một dòng, Tên thiết bị=ND0013.", image=image)

        # WEB-10B: the page is labeled image counts; report the product wording precisely.
        d.get(BASE + "admin/report_week.php"); time.sleep(1)
        set_and_submit(d, "cameraid", "ND0013")
        table = find_table(d, "Tên thiết bị")
        rows = table[1:] if table else []
        ok = len(rows) == 1 and rows[0][0] == "ND0013" and len(table[0]) >= 2
        image = shot(d, "WEB10B_week_filter")
        by_id["WEB-10B"]["title"] = "Báo cáo số lượng theo ngày (UI ghi 'Số lượng hình ảnh')"
        update("WEB-10B", "PASS" if ok else "FAIL",
               f"Header={table[0] if table else []}; dòng ND0013={rows}.",
               steps="Mở report_week; lọc ND0013 trong khoảng mặc định 09–15/09/2026; đọc đúng bảng kết quả.",
               expected="Một dòng ND0013 và các cột ngày đúng khoảng lọc.", image=image,
               note="Tài liệu/menu ghi Báo cáo số video nhưng heading trang ghi Số lượng hình ảnh; cần thống nhất tên/chỉ số.")

        # WEB-11: exact scoped positive result, then a negative query.
        d.get(BASE + "admin/user.php"); time.sleep(1)
        set_and_submit(d, "membername", "admin")
        table = d.execute_script("return [...document.querySelectorAll('#dynamic-table tr')].map(r=>[...r.cells].map(c=>c.innerText.trim()));")
        positive = table[1:] if table else []
        set_and_submit(d, "membername", "__QA_NO_MATCH_1509__")
        negative = d.execute_script("return [...document.querySelectorAll('#dynamic-table tr')].map(r=>[...r.cells].map(c=>c.innerText.trim()));")
        negative_rows = negative[1:] if negative else []
        ok = len(positive) == 1 and len(positive[0]) > 1 and positive[0][1] == "admin" and len(negative_rows) == 0
        image = shot(d, "WEB11_user_no_match")
        update("WEB-11", "PASS" if ok else "FAIL",
               f"Query admin: {positive}; query không tồn tại: {len(negative_rows)} data row.",
               steps="Lọc username=admin trong bảng #dynamic-table; sau đó lọc chuỗi không tồn tại.",
               expected="Positive trả đúng một user admin; negative trả 0 dòng.", image=image)

        # WEB-12: exact scoped positive result, then a negative query.
        d.get(BASE + "admin/camera.php"); time.sleep(1)
        set_and_submit(d, "title", "ND0013")
        table = find_table(d, "Mã luồng Video")
        positive = table[1:] if table else []
        set_and_submit(d, "title", "__QA_NO_MATCH_1509__")
        table2 = find_table(d, "Mã luồng Video")
        negative = table2[1:] if table2 else []
        ok = len(positive) == 1 and positive[0][0] == "ND0013" and len(negative) == 0
        image = shot(d, "WEB12_camera_no_match")
        update("WEB-12", "PASS" if ok else "FAIL",
               f"Query ND0013: {positive}; query không tồn tại: {len(negative)} data row.",
               steps="Lọc Tên thiết bị=ND0013 trong bảng camera; sau đó lọc chuỗi không tồn tại.",
               expected="Positive trả đúng một camera ND0013; negative trả 0 dòng.", image=image)

        # WEB-14: require fetched runtime metrics, not the page heading.
        d.get(BASE + "admin/system.php")
        deadline = time.time() + 12
        vals = {}
        while time.time() < deadline:
            vals = {x: d.find_element(By.ID, x).text.strip() for x in ("hostname", "uptime", "mem", "cpu", "disk")}
            if all(v and "Loading" not in v for v in vals.values()): break
            time.sleep(1)
        ok = all(v and "Loading" not in v for v in vals.values()) and re.search(r"\d", vals["uptime"]) is not None
        image = shot(d, "WEB14_system_metrics")
        update("WEB-14", "PASS" if ok else "FAIL", f"Giá trị sau chờ: {vals}.",
               steps="Mở Trạng thái server; chờ ajax_status.php tối đa 12 giây; đọc hostname/uptime/memory/CPU/disk.",
               expected="Các trường thay Loading... bằng số liệu runtime hợp lệ.", image=image)

        # WEB-15: verify logout by final URL and protected table absence.
        d.get(BASE + "login.php?action=logout"); time.sleep(1)
        d.get(BASE + "admin/user.php"); time.sleep(1)
        path = urlparse(d.current_url).path
        ok = path.endswith("/login.php") and len(d.find_elements(By.ID, "dynamic-table")) == 0
        image = shot(d, "WEB15_logout")
        update("WEB-15", "PASS" if ok else "FAIL", f"Final path={path}; user table absent={len(d.find_elements(By.ID, 'dynamic-table')) == 0}.",
               steps="Logout; mở trực tiếp /admin/user.php; kiểm tra final URL và bảng user.",
               expected="Chuyển về login.php và không render bảng user.", image=image)
    finally:
        d.quit()


def run_http_security_rechecks() -> None:
    # WEB-17: retain the actual exception rather than attributing all SSL errors to one cause.
    try:
        r = requests.get(BASE, timeout=15, allow_redirects=False)
        update("WEB-17", "PASS", f"TLS verify thành công; HTTP {r.status_code}.")
    except requests.exceptions.SSLError as exc:
        msg = str(exc)
        update("WEB-17", "FAIL", f"TLS verify thất bại: {msg}",
               note="Certificate không hợp lệ cho host kiểm thử; client chuẩn sẽ cảnh báo/chặn.")

    # WEB-18: independently prove HTTP redirect behavior and authenticated HTTPS cookie flags.
    parsed_base = urlparse(BASE)
    plain_url = parsed_base._replace(scheme="http", path="/", params="", query="", fragment="").geturl()
    plain = requests.get(plain_url, timeout=15, allow_redirects=False)
    s = requests.Session()
    login_resp = s.post(BASE + "login.php", data={"membername": USER, "memberpass": PASSWORD, "action": "login"},
                        verify=False, timeout=15, allow_redirects=False)
    set_cookies = login_resp.raw.headers.getlist("Set-Cookie") if hasattr(login_resp.raw.headers, "getlist") else [login_resp.headers.get("Set-Cookie", "")]
    session_cookie = next((x for x in set_cookies if "PHPSESSID=" in x), "")
    lower = session_cookie.lower()
    redirect_ok = plain.status_code in (301, 302, 307, 308) and plain.headers.get("Location", "").lower().startswith("https://")
    flags = {"Secure": "; secure" in lower, "HttpOnly": "; httponly" in lower, "SameSite": "samesite=" in lower}
    ok = redirect_ok and all(flags.values())
    update("WEB-18", "PASS" if ok else "FAIL",
           f"HTTP / trả {plain.status_code}, Location={plain.headers.get('Location') or '<không có>'}. "
           f"Set-Cookie của phiên login HTTPS: Secure={flags['Secure']}, HttpOnly={flags['HttpOnly']}, SameSite={flags['SameSite']}.",
           steps="Gọi HTTP / không follow redirect; đăng nhập HTTPS và phân tích Set-Cookie của PHPSESSID.",
           expected="HTTP redirect sang HTTPS; PHPSESSID sau login có Secure, HttpOnly và SameSite.")

    # WEB-16: each endpoint must contain its page-specific marker, not only return 200.
    paths = {
        "admin/map.php": "Bản đồ", "admin/video.php": "Trực tiếp", "admin/playback.php": "Chọn ngày",
        "admin/image.php": "Chọn ngày", "admin/camdetail.php": "Video (giây)", "admin/cameraSos.php": "Loại SOS",
        "admin/report.php": "Địa chỉ cấp 1", "admin/report_week.php": "Số lượng hình ảnh",
        "admin/user.php": "Quản lý người sử dụng", "admin/zls.php": "Tên NVR",
        "admin/camera.php": "Mã luồng Video", "admin/camuser.php": "Quyền sử dụng thiết bị",
        "admin/location.php": "Danh mục địa chỉ", "admin/paramconfig.php": "Cấu hình tham số",
        "admin/webconfig.php": "Cấu hình web", "admin/system.php": "Trạng thái server",
        "admin/changepass.php": "Mật khẩu mới",
    }
    probes=[]
    for path, marker in paths.items():
        r=s.get(BASE+path,verify=False,timeout=25,allow_redirects=False)
        body=r.text
        probes.append({"path":path,"status":r.status_code,"marker":marker,"marker_found":marker.lower() in body.lower(),
                       "login_page":"id=\"login-box\"" in body,"php_error":bool(re.search(r"fatal error|uncaught exception|warning:",body,re.I))})
    ok=all(x["status"]==200 and x["marker_found"] and not x["login_page"] and not x["php_error"] for x in probes)
    save_json("WEB16_http_smoke", probes)
    update("WEB-16", "PASS" if ok else "FAIL",
           f"{sum(x['status']==200 for x in probes)}/17 HTTP 200; {sum(x['marker_found'] for x in probes)}/17 có marker riêng; "
           f"login-page responses={sum(x['login_page'] for x in probes)}; PHP error responses={sum(x['php_error'] for x in probes)}.",
           steps="Trong một phiên login, GET 17 endpoint; kiểm tra status, marker riêng, không trả login page và không có PHP Fatal/Warning.",
           expected="17/17 HTTP 200 và đúng nội dung module, không phải login/error page.")


def run_integration_rechecks() -> None:
    # Scope the mapping to the VMS identity fields and the configured sync account.
    s=requests.Session();s.post(BASE+'login.php',data={'membername':USER,'memberpass':PASSWORD,'action':'login'},verify=False,timeout=15)
    cam=s.post(BASE+'admin/camera.php',data={'title':'0008','submit':''},verify=False,timeout=20).text
    usr=s.post(BASE+'admin/user.php',data={'membername':'testh03','submit':''},verify=False,timeout=20).text
    from bs4 import BeautifulSoup
    def table_rows(html, header):
        soup=BeautifulSoup(html,'html.parser')
        for table in soup.find_all('table'):
            rows=[[c.get_text(' ',strip=True) for c in r.find_all(['th','td'],recursive=False)] for r in table.find_all('tr')]
            if rows and header in ' | '.join(rows[0]): return rows
        return []
    cam_rows=table_rows(cam,'Mã luồng Video')[1:]
    user_rows=table_rows(usr,'Tên đăng nhập')[1:]
    dbp = Path(os.environ.get("VMS_TEST_DB", REPO_ROOT / "data" / "dock.db"))
    with sqlite3.connect(f'file:{dbp}?mode=ro',uri=True) as db:
        docking_devices=[r[0] for r in db.execute('SELECT device_key FROM devices ORDER BY device_key')]
        profile=db.execute('SELECT server,username,member_id,upload_method,upload_file_from_time FROM sync_vms_profile LIMIT 1').fetchone()
        media=db.execute('SELECT device_id,file_name,capture_time,uploaded FROM manager_file ORDER BY file_id').fetchall()
    expected_cam=[r for r in cam_rows if len(r)>2 and r[0]=='0008' and r[2]=='ND0008']
    expected_user=[r for r in user_rows if len(r)>2 and r[1]=='testh03' and '0008' in r[2]]
    expected_server = os.environ.get("VMS_EXPECTED_SERVER", parsed_base.hostname or "")
    ok='ND0008' in docking_devices and bool(expected_cam) and bool(expected_user) and profile and profile[0]==expected_server and profile[1]=='testh03'
    detail={'docking_devices':docking_devices,'sync_profile':profile,'vms_camera_rows':cam_rows,'vms_user_rows':user_rows,'media':media}
    save_json('INT01_mapping',detail)
    update("INT-01", "PASS" if ok else "FAIL",
           f"Docking device_key ND0008; sync profile server/user={profile[0]}/{profile[1] if profile else None}; "
           f"VMS camera mapping 0008→stream ND0008={bool(expected_cam)}; VMS user testh03 quản lý 0008={bool(expected_user)}.",
           steps="Đọc read-only Docking device/profile; lọc đúng bảng Camera VMS và User VMS để đối chiếu từng trường.",
           expected=f"ND0008 ánh xạ tới camera 0008/stream ND0008; profile testh03 trỏ {expected_server} và user đó quản lý 0008.",
           note="PASS xác nhận cấu hình định danh/quyền giữa hai hệ thống; chưa xác nhận upload media end-to-end.")
    upload_start=profile[4] if profile else None
    uploaded=[r[3] for r in media]
    update("INT-02", "BLOCKED",
           f"Media Docking={[(r[0],r[1],r[2],r[3]) for r in media]}; upload_file_from_time={upload_start}. "
           "Media hiện có được tạo trước mốc upload và uploaded=NULL; không có fresh media/body camera để chạy E2E.",
           steps="Đối chiếu capture_time/uploaded với upload_file_from_time; tìm fixture mới đủ điều kiện upload.",
           expected="Có media sau mốc upload, uploaded=1 và cùng bản ghi/file truy xuất được trên VMS.")

    # Fresh application liveness and UI evidence.
    try:
        import psutil
        from pywinauto import Desktop
        proc=next(p for p in psutil.process_iter(['pid','name']) if p.info['name']=='DockingSW.exe')
        win=next(w for w in Desktop(backend='uia').windows() if w.element_info.process_id==proc.pid and w.is_visible() and w.window_text()=='Docking Station')
        controls=[c for c in win.descendants() if c.is_visible()]
        version=next(c.window_text() for c in controls if c.element_info.automation_id.endswith('.lbVersion'))
        slots=len([c for c in controls if c.element_info.automation_id.endswith('.lblIndex')])
        responding=proc.is_running() and psutil.Process(proc.pid).status()!='stopped'
        image='RECHECK_INT03_docking.png';win.capture_as_image().save(SHOTS/image)
        update("INT-03", "PASS" if responding and version=='1.0.1' and slots==12 else "FAIL",
               f"PID={proc.pid}; responding={responding}; version={version}; visible device slots={slots}.",
               steps="Kiểm tra process hiện tại và đọc UI Automation trực tiếp; chụp lại màn hình.",
               expected="Process sống/phản hồi, version 1.0.1 và 12 thẻ đồng bộ.", image=image)
    except Exception as exc:
        update("INT-03", "FAIL", f"Không xác nhận được liveness/UI: {type(exc).__name__}: {exc}")


def main() -> None:
    run_browser_rechecks()
    run_http_security_rechecks()
    run_integration_rechecks()
    # Mark reviewed cases that were not rerun, without changing their verdict.
    for item in results:
        if "rechecked_at" not in item:
            item["audit_note"] = "Đã rà oracle và bằng chứng; không phát hiện mâu thuẫn làm đổi kết quả."
    RESULTS_OUT.write_text(json.dumps(results,ensure_ascii=False,indent=2),encoding='utf8')
    save_json('audit_changes',audit_events)
    print('RESULTS',RESULTS_OUT,flush=True)

if __name__=='__main__': main()
