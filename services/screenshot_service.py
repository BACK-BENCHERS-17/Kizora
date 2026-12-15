"""Render trusted, locally generated HTML into a PNG preview."""

from __future__ import annotations

import base64
import tempfile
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
