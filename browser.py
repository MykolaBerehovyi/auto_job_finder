import config
import random
import time
import os
from pathlib import Path
import shutil
import subprocess
from contextlib import contextmanager
from contextvars import ContextVar
from playwright.sync_api import Error


_unattended = ContextVar("workua_unattended", default=False)


class ManualActionRequired(RuntimeError):
    def __init__(self, reason, url=None):
        super().__init__(reason)
        self.reason = reason
        self.url = url


@contextmanager
def unattended_mode(enabled=True):
    """Scope noninteractive behavior to this invocation, including nested calls."""
    token = _unattended.set(enabled)
    try:
        yield
    finally:
        _unattended.reset(token)


def open_manual_login():
    """Open the bot's profile in ordinary Chrome for interactive sign-in."""
    if _unattended.get():
        raise ManualActionRequired("Manual login was requested in unattended mode.",
                                   f"{config.BASE_URL}/jobseeker/login/")
    if config.BROWSER_CHANNEL != "chrome":
        raise RuntimeError('Для ручного входа установите BROWSER_CHANNEL = "chrome" в config.py.')
    candidates = [
        Path(os.environ.get("PROGRAMFILES", "C:/Program Files")) / "Google/Chrome/Application/chrome.exe",
        Path(os.environ.get("PROGRAMFILES(X86)", "C:/Program Files (x86)")) / "Google/Chrome/Application/chrome.exe",
        Path(os.environ.get("LOCALAPPDATA", "")) / "Google/Chrome/Application/chrome.exe",
    ]
    executable = next((str(path) for path in candidates if path.is_file()), None)
    executable = executable or shutil.which("chrome") or shutil.which("google-chrome")
    if not executable:
        raise RuntimeError("Не найден установленный Google Chrome.")
    print("\nОткрываем обычный Chrome с профилем бота browser_data.", flush=True)
    print("Сначала остановите автоотклики и закройте ранее открытые окна браузера бота.", flush=True)
    subprocess.Popen([
        executable, f"--user-data-dir={config.BROWSER_DATA_DIR}",
        "--profile-directory=Default", f"{config.BASE_URL}/jobseeker/login/",
    ])
    print("Войдите в Work.ua вручную. Затем закройте ВСЕ окна этого профиля Chrome.", flush=True)
    print("После закрытия браузера нажмите Enter здесь и запустите отклики заново.", flush=True)
    input("Press Enter to continue (Ctrl+C to stop): ")
    return 0


def open_browser(playwright):
    browser = playwright.chromium.launch_persistent_context(
        user_data_dir=str(config.BROWSER_DATA_DIR),
        headless=False,
        channel=config.BROWSER_CHANNEL,
    )
    browser.set_default_timeout(config.PAGE_TIMEOUT_MS)
    browser.set_default_navigation_timeout(config.PAGE_TIMEOUT_MS)
    return browser


def manual_action(page, message):
    if _unattended.get():
        try:
            url = page.url
        except Error:
            url = None
        raise ManualActionRequired(message, url)
    print(f"Manual action required: {message}", flush=True)
    print("Complete the action in the open browser. The browser stays open.", flush=True)
    page.bring_to_front()
    try:
        input("Press Enter to continue (Ctrl+C to stop): ")
    except EOFError:
        print("No interactive stdin. Restart from a terminal to continue.", flush=True)
        while not page.is_closed():
            try:
                page.wait_for_timeout(1000)
            except Error:
                break
        raise KeyboardInterrupt


def challenge_visible(page):
    if page.is_closed():
        return False
    text = page.locator("body").inner_text(timeout=5000).lower()
    return any(marker in text for marker in (
        "перевірка надійності підключення", "work.ua має перевірити безпеку",
        "verify you are human", "checking your browser", "just a moment",
    )) or any(
        frame.is_visible()
        for frame in page.locator(
            'iframe[src*="challenges.cloudflare.com"], iframe[title*="reCAPTCHA"], '
            'iframe[title*="hCaptcha"]'
        ).all()
    )


def wait_for_manual_checks(page):
    while challenge_visible(page):
        manual_action(page, "Work.ua is showing a CAPTCHA or connection check.")


def navigate(page, url):
    time.sleep(random.uniform(*config.REQUEST_DELAY))
    response = page.goto(url, wait_until="domcontentloaded")
    blocked = challenge_visible(page)
    wait_for_manual_checks(page)
    if blocked:
        # Human interaction may have opened another page. Return to the requested URL.
        if page.url != url:
            response = page.goto(url, wait_until="domcontentloaded")
            wait_for_manual_checks(page)
        return
    if response and response.status >= 400:
        raise RuntimeError(f"Work.ua returned HTTP {response.status}: {url}")


