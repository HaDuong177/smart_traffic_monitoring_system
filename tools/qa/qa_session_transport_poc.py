from __future__ import annotations

import os
import time
from urllib.parse import urlsplit, urlunsplit

from selenium import webdriver
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.common.by import By


options = Options()
for arg in ("--headless=new", "--ignore-certificate-errors", "--window-size=1400,900"):
    options.add_argument(arg)

driver = webdriver.Chrome(options=options)
base = os.environ.get("VMS_TEST_URL", "https://127.0.0.1/").rstrip("/") + "/"
parts = urlsplit(base)
http_base = urlunsplit(("http", parts.netloc, "/", "", ""))
username = os.environ.get("VMS_TEST_USER", "admin")
try:
    driver.get(base + "login.php")
    driver.find_element(By.ID, "membername").send_keys(username)
    driver.find_element(By.ID, "memberpass").send_keys(os.environ["VMS_TEST_PASSWORD"])
    driver.find_element(By.CSS_SELECTOR, "button[type=submit]").click()
    time.sleep(2)

    cookie = next((c for c in driver.get_cookies() if c["name"] == "PHPSESSID"), None)
    https_logged_in = "/admin/" in driver.current_url and cookie is not None

    driver.get(http_base + "admin/user.php")
    time.sleep(2)
    http_kept_session = (
        driver.current_url.startswith("http://")
        and len(driver.find_elements(By.ID, "dynamic-table")) > 0
    )

    print("https_login_success=", https_logged_in)
    print("cookie_secure=", cookie.get("secure") if cookie else None)
    print("cookie_http_only=", cookie.get("httpOnly") if cookie else None)
    print("cookie_same_site=", cookie.get("sameSite") if cookie else None)
    print("http_kept_authenticated_session=", http_kept_session)
    print("final_scheme=", driver.current_url.split(":", 1)[0])

    # End the test session without changing application data.
    driver.get(base + "login.php?action=logout")
    time.sleep(1)
finally:
    driver.quit()
