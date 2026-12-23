"""Interactive browser login for Xianyu."""

import time
import os
from urllib.parse import urlsplit, unquote

from dotenv import set_key
from loguru import logger


HOME_URL = "https://www.goofish.com/"
MESSAGES_URL = "https://www.goofish.com/im"
COOKIE_URLS = [HOME_URL, "https://h5api.m.goofish.com/", "https://passport.goofish.com/"]
REQUIRED_COOKIES = {"unb", "cookie2", "_m_h5_tk"}


def login_with_browser(timeout=600):
    """Open an isolated browser and wait for the user to log in."""
    from playwright.sync_api import Error, sync_playwright

    proxy_url = os.getenv("XIANYU_PROXY_URL", "").strip()
    options = {}
    if proxy_url:
        proxy = urlsplit(proxy_url)
        scheme = "socks5" if proxy.scheme == "socks5h" else proxy.scheme
        if scheme == "socks5" and proxy.username:
            raise RuntimeError("Chromium 扫码登录需使用无认证 SOCKS5 或支持认证的 HTTP CONNECT 代理")
        browser_proxy = {"server": f"{scheme}://{proxy.hostname}:{proxy.port}"}
        if proxy.username:
            browser_proxy["username"] = unquote(proxy.username)
            browser_proxy["password"] = unquote(proxy.password or "")
        options["proxy"] = browser_proxy

    with sync_playwright() as playwright:
        browser = None
        for channel in ("msedge", "chrome", None):
            try:
                browser = playwright.chromium.launch(channel=channel, headless=False, **options)
                break
            except Error:
                continue
        if browser is None:
            raise RuntimeError("无法启动 Edge、Chrome 或 Playwright Chromium")

        try:
            context = browser.new_context()
            page = context.new_page()
            page.goto(HOME_URL, wait_until="domcontentloaded", timeout=60000)
            try:
                page.get_by_text("登录", exact=True).first.click(timeout=3000)
            except Error:
                pass  # The page may already be showing its login dialog.
            logger.info("请使用手机闲鱼扫码；如未显示登录二维码，请点击网页中的登录")
            deadline = time.monotonic() + timeout
            opened_messages = False

            while time.monotonic() < deadline and browser.is_connected():
                cookies = {
                    cookie["name"]: cookie["value"]
                    for cookie in context.cookies(COOKIE_URLS)
                    if cookie["value"]
                }
                if {"unb", "cookie2"}.issubset(cookies) and not opened_messages:
                    opened_messages = True
                    logger.info("检测到登录，正在打开消息页面")
                    page.goto(MESSAGES_URL, wait_until="domcontentloaded", timeout=60000)
                    continue
                if opened_messages and REQUIRED_COOKIES.issubset(cookies):
                    return "; ".join(f"{name}={value}" for name, value in cookies.items())
                if page.is_closed():
                    break
                page.wait_for_timeout(1000)

            raise RuntimeError("未检测到完整登录凭证，请重新扫码或使用手动 Cookie 登录")
        finally:
            browser.close()


if __name__ == "__main__":
    try:
        cookie = login_with_browser()
        set_key(".env", "COOKIES_STR", cookie)
        logger.success("登录凭证已保存到本地 .env")
    except Exception as error:
        logger.error(f"浏览器登录失败: {error}")
        raise SystemExit(1)
