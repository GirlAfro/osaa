"""Optional interactive Selenium checks. Separate from pytest and the database fixtures."""

import argparse
from getpass import getpass
from pathlib import Path
from urllib.parse import urlsplit

from selenium import webdriver
from selenium.common.exceptions import TimeoutException, WebDriverException
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions as conditions
from selenium.webdriver.support.ui import WebDriverWait


DESTINATIONS = {
    "AUTH-001": ("/users", "Users"),
    "AUTH-002": ("/", "Engagements"),
    "PORTAL-001": ("/", "Engagements"),
    "AUTH-003": ("/", "My engagements"),
    "AUTH-006": ("/change-password", "Change password"),
}
EMPTY_FIELDS = {
    "AUTH-009": ("", "dummy", "username"),
    "AUTH-010": ("assessor@example.test", "", "password"),
    "AUTH-011": ("", "", "username"),
}


def check_page(driver, origin, path, heading):
    wait = WebDriverWait(driver, 10)
    wait.until(conditions.url_to_be(origin + path))
    wait.until(lambda browser: browser.find_element(By.TAG_NAME, "h1").text == heading)
    if driver.current_url != origin + path:
        raise AssertionError


def check_login(driver, origin, case):
    driver.get(origin + ("/users" if case == "AUTH-018" else "/login"))
    check_page(driver, origin, "/login", "Please sign in")
    if case == "AUTH-018":
        return
    username = driver.find_element(By.NAME, "username")
    password = driver.find_element(By.NAME, "password")
    if password.get_attribute("type") != "password":
        raise AssertionError
    if case in EMPTY_FIELDS:
        email, secret, missing = EMPTY_FIELDS[case]
    else:
        email = input("Disposable account email ending in @example.test: ").strip()
        if not email.lower().endswith("@example.test"):
            raise ValueError
        secret = getpass("Disposable account password: ")
    if driver.current_url != origin + "/login":
        raise AssertionError
    if email:
        username.send_keys(email)
    if secret:
        password.send_keys(secret)
    driver.find_element(By.CSS_SELECTOR, ".login-card button[type=submit]").click()
    if case in EMPTY_FIELDS:
        invalid = driver.find_elements(By.CSS_SELECTOR, ".login-card input:invalid")
        if not invalid or invalid[0].get_attribute("name") != missing:
            raise AssertionError
        check_page(driver, origin, "/login", "Please sign in")
    else:
        check_page(driver, origin, *DESTINATIONS[case])


def check_section_alignment(menu, content):
    # Check all eight sections beyond Overview in the lead's desktop menu.
    buttons = menu.find_elements(By.TAG_NAME, "button")
    assert len(buttons) == 9
    for button in buttons[1:]:
        button.click()
        assert button.get_attribute("aria-current") == "page"
        title = content.find_element(By.CSS_SELECTOR, ".section-title")
        assert title.get_attribute("textContent").strip() == button.text
        if button.text == "Report":
            report_heading = WebDriverWait(content, 10).until(
                conditions.visibility_of_element_located((By.CSS_SELECTOR, ".report-header > .panel-heading"))
            )
            assessment = menu.find_element(By.TAG_NAME, "h2")
            assert abs(report_heading.rect["y"] - assessment.rect["y"]) <= 1
            assert report_heading.rect["height"] == assessment.rect["height"]
        first = content.find_element(By.CSS_SELECTOR, ".section-title + *")
        assert abs(first.rect["y"] - menu.rect["y"]) <= 1
        if button.text == "AI consent":
            header = first.find_element(By.CSS_SELECTOR, ".panel-heading")
            assert header.rect["height"] == menu.find_element(By.TAG_NAME, "h2").rect["height"]


def check_portal(driver):
    # Use a disposable lead account with at least one test engagement.
    wait = WebDriverWait(driver, 10)
    driver.set_window_size(1440, 960)
    wait.until(conditions.element_to_be_clickable((By.CSS_SELECTOR, ".portal table tbody a"))).click()
    menu = wait.until(conditions.visibility_of_element_located((By.CSS_SELECTOR, ".engagement-menu")))
    menu.find_element(By.XPATH, ".//button[normalize-space()='Overview']").click()
    content = driver.find_element(By.CSS_SELECTOR, ".engagement-content")
    assert menu.rect["x"] + menu.rect["width"] <= content.rect["x"]
    title = content.find_element(By.CSS_SELECTOR, ".section-title")
    assessment = menu.find_element(By.TAG_NAME, "h2")
    stats = content.find_element(By.CSS_SELECTOR, ".stat-grid")
    overview = menu.find_element(By.CSS_SELECTOR, "[aria-current='page']")
    headers = stats.find_elements(By.CSS_SELECTOR, ".panel-heading")
    assert len(headers) == 5
    for header in headers:
        assert abs(header.rect["y"] - assessment.rect["y"]) <= 1
        assert header.rect["height"] == assessment.rect["height"]
    first_value = stats.find_element(By.CSS_SELECTOR, ".panel-body")
    assert abs(first_value.rect["y"] - overview.rect["y"]) <= 1
    heading = driver.find_element(By.CSS_SELECTOR, ".page-header h1")
    assert heading.value_of_css_property("text-align") == "left"
    assert title.value_of_css_property("text-align") == "left"
    assert stats.find_elements(By.CSS_SELECTOR, ".panel-body")[1].text == "Lead"
    team = wait.until(conditions.visibility_of_element_located((By.CSS_SELECTOR, ".team-table")))
    role = team.find_element(By.TAG_NAME, "select")
    remove = team.find_element(By.CSS_SELECTOR, ".btn-danger")
    assert role.rect["height"] == remove.rect["height"] == 32
    assert not driver.find_elements(By.CSS_SELECTOR, ".progress-panel .form-hint")
    check_section_alignment(menu, content)
    menu.find_element(By.XPATH, ".//button[normalize-space()='Evidence']").click()
    wait.until(lambda browser: browser.find_element(
        By.CSS_SELECTOR, ".engagement-menu [aria-current='page']"
    ).text == "Evidence")
    assert content.find_element(By.CSS_SELECTOR, ".section-title").text.upper() == "EVIDENCE"
    evidence = wait.until(conditions.visibility_of_element_located((By.CSS_SELECTOR, ".evidence-table")))
    assert not evidence.find_elements(By.CSS_SELECTOR, ".rejection-notice")
    assert evidence.get_property("scrollWidth") <= evidence.get_property("clientWidth") + 1
    driver.set_window_size(800, 900)
    wait.until(lambda _: menu.rect["y"] + menu.rect["height"] <= content.rect["y"])
    assert menu.find_element(By.CSS_SELECTOR, "[aria-current='page']").text == "Evidence"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("case", choices=[*DESTINATIONS, *EMPTY_FIELDS, "AUTH-018"])
    parser.add_argument("--origin", required=True, help="Isolated local frontend origin")
    parser.add_argument("--driver", required=True, type=Path, help="Installed ChromeDriver path")
    args = parser.parse_args()
    origin = args.origin.rstrip("/")
    url = urlsplit(origin)
    if url.hostname not in {"localhost", "127.0.0.1"} or url.scheme not in {"http", "https"}:
        parser.error("Use an isolated loopback test site.")
    if url.username is not None or url.path or url.query or url.fragment:
        parser.error("Enter only the test origin and port.")
    if not args.driver.is_file():
        parser.error("Provide an existing ChromeDriver executable.")
    print("Confirm the frontend and API both use disposable test data.")
    if input("Type ISOLATED to proceed: ") != "ISOLATED":
        return 2
    try:
        with webdriver.Chrome(service=Service(str(args.driver.resolve()))) as driver:
            check_login(driver, origin, args.case)
            if args.case == "PORTAL-001":
                check_portal(driver)
    except (TimeoutException, AssertionError):
        print(args.case, "FAIL - expected route, heading or form check did not match")
        return 1
    except (ValueError, WebDriverException):
        print(args.case, "BLOCKED - check the fixture, browser and driver setup")
        return 2
    print(args.case, "PASS - browser checks only")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
