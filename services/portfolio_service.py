"""Build a downloadable static portfolio only from verified source-page data."""

from __future__ import annotations

import html
import io
import re
import urllib.parse
import zipfile


def build_portfolio_bundle(pages: list[dict]) -> dict:
    verified_pages = []
    for page in (pages or [])[:2]:
        if not isinstance(page, dict):
            continue
        status = page.get("status_code")
        content = re.sub(r"\s+", " ", str(page.get("content") or "")).strip()
        if content and (status is None or 200 <= int(status) < 300):
            verified_pages.append((page, content[:3200]))

    if not verified_pages:
        return {
            "ok": False,
            "error": "No readable public source page was verified. No portfolio file was created.",
        }

    source_rows = []
    for page, _ in verified_pages:
        source_url = str(page.get("url") or "")
        parsed = urllib.parse.urlparse(source_url)
        if parsed.scheme not in ("http", "https") or not parsed.hostname:
            continue
        source_rows.append((source_url, parsed.hostname))

    if not source_rows:
        return {"ok": False, "error": "The inspected page did not return a valid source URL."}

    first_page, first_content = verified_pages[0]
    source_title = str(first_page.get("title") or first_page.get("h1") or source_rows[0][1]).strip()[:100]
    page_title = source_title or source_rows[0][1]
    description = str(first_page.get("meta_description") or "").strip()[:400]
    excerpt = first_content[:520]
    escaped_title = html.escape(page_title)
    escaped_description = html.escape(description)
    escaped_excerpt = html.escape(excerpt)
    source_links = "".join(
        f'<li><a href="{html.escape(url, quote=True)}" target="_blank" rel="noopener noreferrer">'
        f'{html.escape(host)}</a></li>'
        for url, host in source_rows
    )
    about_section = (
        f"<p>{escaped_description}</p>"
        if escaped_description
        else "<p>No verified biography was present in the supplied public source.</p>"
    )

    index_html = f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <meta name="description" content="{html.escape(description, quote=True)}">
  <title>{escaped_title} | Portfolio</title>
  <link rel="stylesheet" href="style.css">
</head>
<body>
  <header class="hero">
    <nav aria-label="Main navigation"><a href="#about">About</a><a href="#sources">Sources</a></nav>
    <p class="eyebrow">Portfolio</p>
    <h1>{escaped_title}</h1>
    <p class="intro">{about_section[3:-4] if description else "A personal portfolio built from the supplied public source."}</p>
  </header>
  <main>
    <section id="about" class="panel">
      <p class="eyebrow">About</p>
      <h2>Public profile</h2>
      {about_section}
      <p class="note">Only details found in the supplied public page are included. Add or correct personal details before publishing.</p>
    </section>
    <section class="panel">
      <p class="eyebrow">Source excerpt</p>
      <h2>What the page says</h2>
      <p>{escaped_excerpt}</p>
    </section>
    <section id="sources" class="panel">
      <p class="eyebrow">References</p>
      <h2>Public sources</h2>
      <ul>{source_links}</ul>
    </section>
  </main>
  <footer>Review all details and links before publishing.</footer>
</body>
</html>
"""

    style_css = """* { box-sizing: border-box; }
:root { color-scheme: dark; font-family: Inter, ui-sans-serif, system-ui, sans-serif; }
body { margin: 0; background: #080b12; color: #eef2ff; line-height: 1.65; }
a { color: #b7c8ff; }
.hero { min-height: 58vh; padding: 2rem max(7vw, 1.25rem) 5rem; display: flex; flex-direction: column; justify-content: center; background: radial-gradient(ellipse at 75% 15%, #273d68, transparent 48%), #101827; }
nav { display: flex; justify-content: flex-end; gap: 1.5rem; margin-bottom: auto; }
nav a { color: #dce5ff; text-decoration: none; }
.eyebrow { color: #9fb6ee; font-size: .75rem; font-weight: 700; letter-spacing: .16em; text-transform: uppercase; }
h1 { max-width: 900px; margin: .25rem 0; font-size: clamp(3rem, 11vw, 7rem); line-height: .98; letter-spacing: -.06em; }
.intro { max-width: 680px; color: #c5cee0; font-size: clamp(1.05rem, 2vw, 1.35rem); }
main { width: min(940px, 88vw); margin: -2rem auto 4rem; position: relative; }
.panel { margin-bottom: 1.25rem; padding: clamp(1.4rem, 4vw, 2.5rem); border: 1px solid #26334b; border-radius: 1.25rem; background: #111827; box-shadow: 0 18px 60px #0005; }
h2 { margin: .2rem 0 1rem; font-size: clamp(1.6rem, 4vw, 2.35rem); letter-spacing: -.035em; }
.note { margin-top: 1.5rem; color: #aab6cb; font-size: .9rem; }
li { margin: .5rem 0; }
footer { padding: 2rem 1rem; color: #9aa8bf; text-align: center; }
@media (max-width: 600px) { nav { justify-content: flex-start; margin-bottom: 5rem; } .hero { min-height: 65vh; } }
"""

    readme = (
        "Static portfolio bundle\n"
        "=======================\n\n"
        "Files: index.html and style.css\n"
        "Content is limited to metadata and visible text returned by the supplied public source page.\n"
        "No skills, projects, location, or personal claims were added unless they appeared in that source.\n"
        "Review the profile and references before publishing. This package has not been deployed online.\n\n"
        "Sources:\n" + "\n".join(f"- {url}" for url, _ in source_rows) + "\n"
    )
    preview_bytes = None
    preview_error = ""
    try:
        from services.screenshot_service import render_html_screenshot
        preview_bytes = render_html_screenshot(index_html, style_css)
    except RuntimeError as exc:
        preview_error = str(exc)

    slug = re.sub(r"[^a-z0-9]+", "-", page_title.lower()).strip("-")[:40] or "portfolio"
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED) as bundle:
        bundle.writestr("index.html", index_html)
        bundle.writestr("style.css", style_css)
        bundle.writestr("README.txt", readme)

    return {
        "ok": True,
        "filename": f"{slug}-portfolio.zip",
        "title": f"{page_title} portfolio",
        "bytes": output.getvalue(),
        "size": output.tell(),
        "sources": [url for url, _ in source_rows],
        "preview_bytes": preview_bytes,
        "preview_error": preview_error,
    }
