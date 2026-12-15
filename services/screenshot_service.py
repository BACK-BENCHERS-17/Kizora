"""Render trusted, locally generated HTML into a PNG preview."""

from __future__ import annotations

import base64
import ipaddress
import re
import socket
import tempfile
import urllib.parse
from pathlib import Path


def render_html_screenshot(html: str, css: str, width: int = 1440) -> bytes:
    try:
        from selenium import webdriver
        from selenium.common.exceptions import WebDriverException
    except ImportError as exc:
        raise RuntimeError("The screenshot renderer is not installed on this server.") from exc

    try:
        with tempfile.TemporaryDirectory(prefix="kizora-preview-") as temp_dir:
            page = Path(temp_dir) / "index.html"
            stylesheet = Path(temp_dir) / "style.css"
            page.write_text(html, encoding="utf-8")
            stylesheet.write_text(css, encoding="utf-8")

            options = webdriver.ChromeOptions()
            options.add_argument("--headless=new")
            options.add_argument("--no-sandbox")
            options.add_argument("--disable-dev-shm-usage")
            options.add_argument("--disable-gpu")
            options.add_argument(f"--window-size={max(960, min(int(width), 1440))},1000")

            with webdriver.Chrome(options=options) as browser:
                browser.set_page_load_timeout(15)
                browser.get(page.as_uri())
                metrics = browser.execute_cdp_cmd("Page.getLayoutMetrics", {})
                size = metrics.get("cssContentSize") or metrics.get("contentSize") or {}
                page_width = min(max(int(size.get("width", 0)), 960), 1440)
                page_height = min(max(int(size.get("height", 0)), 800), 5000)
                if not page_width or not page_height:
                    raise RuntimeError("The browser returned empty page dimensions.")
                captured = browser.execute_cdp_cmd(
                    "Page.captureScreenshot",
                    {
                        "format": "png",
                        "captureBeyondViewport": True,
                        "clip": {
                            "x": 0,
                            "y": 0,
                            "width": page_width,
                            "height": page_height,
                            "scale": 1,
                        },
                    },
                )
                image = base64.b64decode(captured.get("data") or "", validate=True)
                if not image.startswith(b"\x89PNG\r\n\x1a\n"):
                    raise RuntimeError("The browser returned an invalid screenshot.")
                return image
    except WebDriverException as exc:
        raise RuntimeError(
            "A Chrome/Chromium browser is not available in this deployment."
        ) from exc
    except (OSError, ValueError) as exc:
        raise RuntimeError("The browser could not capture a portfolio screenshot.") from exc


def _validate_public_screenshot_url(url: str) -> tuple[str, str, str]:
    raw = (url or "").strip()
    if not raw or any(ord(char) < 32 or char.isspace() for char in raw):
        raise ValueError("Provide a valid public website URL.")
    parsed = urllib.parse.urlsplit(raw)
    if parsed.scheme.lower() not in ("http", "https") or not parsed.hostname:
        raise ValueError("Only public HTTP or HTTPS website URLs can be captured.")
    if parsed.username is not None or parsed.password is not None:
        raise ValueError("Website URLs must not contain credentials.")
    try:
        port = parsed.port
    except ValueError as exc:
        raise ValueError("The website URL has an invalid port.") from exc
    expected_port = 80 if parsed.scheme.lower() == "http" else 443
    if port is not None and port != expected_port:
        raise ValueError("Only standard HTTP and HTTPS ports can be captured.")

    host = parsed.hostname.rstrip(".").encode("idna").decode("ascii").lower()
    if not host or not re.fullmatch(r"[a-z0-9.-]+", host):
        raise ValueError("The website URL contains an invalid hostname.")
    try:
        direct_ip = ipaddress.ip_address(host)
    except ValueError:
        direct_ip = None

    if direct_ip is not None:
        addresses = [direct_ip]
    else:
        try:
            results = socket.getaddrinfo(host, port or (443 if parsed.scheme.lower() == "https" else 80), type=socket.SOCK_STREAM)
        except OSError as exc:
            raise RuntimeError("The website host could not be resolved.") from exc
        addresses = []
        for result in results:
            address_text = str(result[4][0]).split("%", 1)[0]
            try:
                address = ipaddress.ip_address(address_text)
            except ValueError:
                continue
            if address not in addresses:
                addresses.append(address)

    if not addresses or any(not address.is_global for address in addresses):
        raise ValueError("The website host must resolve only to public IP addresses.")
    ipv4_addresses = [address for address in addresses if address.version == 4]
    if not ipv4_addresses:
        raise ValueError("The website host must have a public IPv4 address for safe capture.")
    return urllib.parse.urlunsplit(parsed), host, str(ipv4_addresses[0])


def render_url_screenshot(url: str, width: int = 1440) -> bytes:
    """Capture a public URL with JavaScript disabled and DNS pinned to a verified public IP."""
    target, host, pinned_ip = _validate_public_screenshot_url(url)
    try:
        from selenium import webdriver
        from selenium.common.exceptions import WebDriverException
    except ImportError as exc:
        raise RuntimeError("The screenshot renderer is not installed on this server.") from exc

    try:
        options = webdriver.ChromeOptions()
        options.add_argument("--headless=new")
        options.add_argument("--no-sandbox")
        options.add_argument("--disable-dev-shm-usage")
        options.add_argument("--disable-gpu")
        options.add_argument("--disable-extensions")
        options.add_argument("--incognito")
        options.add_argument("--disable-background-networking")
        options.add_argument(f"--host-resolver-rules=MAP {host} {pinned_ip},MAP * ~NOTFOUND")
        options.add_argument(f"--window-size={max(960, min(int(width), 1440))},1000")

        with webdriver.Chrome(options=options) as browser:
            browser.set_page_load_timeout(15)
            browser.execute_cdp_cmd("Emulation.setScriptExecutionDisabled", {"value": True})
            browser.get(target)
            final_url = urllib.parse.urlsplit(browser.current_url)
            if final_url.scheme.lower() not in ("http", "https") or (final_url.hostname or "").lower().rstrip(".") != host:
                raise RuntimeError("The website redirected to another host; capture was blocked for safety.")
            metrics = browser.execute_cdp_cmd("Page.getLayoutMetrics", {})
            size = metrics.get("cssContentSize") or metrics.get("contentSize") or {}
            page_width = min(max(int(size.get("width", 0)), 960), 1440)
            page_height = min(max(int(size.get("height", 0)), 800), 5000)
            if not page_width or not page_height:
                raise RuntimeError("The browser returned empty page dimensions.")
            captured = browser.execute_cdp_cmd(
                "Page.captureScreenshot",
                {
                    "format": "png",
                    "captureBeyondViewport": True,
                    "clip": {
                        "x": 0,
                        "y": 0,
                        "width": page_width,
                        "height": page_height,
                        "scale": 1,
                    },
                },
            )
            image = base64.b64decode(captured.get("data") or "", validate=True)
            if not image.startswith(b"\x89PNG\r\n\x1a\n"):
                raise RuntimeError("The browser returned an invalid screenshot.")
            return image
    except WebDriverException as exc:
        raise RuntimeError("A browser could not load and capture this website.") from exc
    except (OSError, ValueError) as exc:
        raise RuntimeError("The browser could not capture this website.") from exc
