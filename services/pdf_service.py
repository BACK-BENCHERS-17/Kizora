"""Kizora AI PDF Generator: high-speed, serverless-safe document and routine PDF generator."""

import io
import re
from datetime import datetime, timezone

try:
    from fpdf import FPDF
    from fpdf.enums import XPos, YPos
    _HAS_FPDF = True
except ImportError:
    FPDF = object  # type: ignore
    XPos = None
    YPos = None
    _HAS_FPDF = False


def _safe_latin1(text: str) -> str:
    """Clean characters to ensure safe rendering with standard Helvetica."""
    if not text:
        return ""
    replacements = {
        "–": "-", "—": "-", "’": "'", "‘": "'", "“": '"', "”": '"',
        "•": "*", "…": "...", "₹": "Rs.", "€": "EUR", "£": "GBP",
        "✓": "[OK]", "✨": "*", "⚡": "*", "🤖": "", "🧠": "", "🔍": "",
        "📄": "", "⏰": "", "💎": "", "👍": "", "🔥": "",
    }
    s = text
    for k, v in replacements.items():
        s = s.replace(k, v)
    return s.encode("latin-1", "replace").decode("latin-1")


class KizoraDocumentPDF(FPDF):
    def __init__(self, doc_title: str = "Kizora Document"):
        super().__init__(orientation="P", unit="mm", format="A4")
        self.doc_title = _safe_latin1(doc_title)
        self.set_auto_page_break(auto=True, margin=15)

    def header(self):
        self.set_font("Helvetica", "B", 9)
        self.set_text_color(110, 115, 130)
        self.cell(0, 7, "KIZORA AI DOCUMENT ENGINE", border=0, align="L")
        self.cell(0, 7, _safe_latin1(datetime.now(timezone.utc).strftime("%d %b %Y")), border=0, align="R", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        self.set_draw_color(220, 225, 235)
        self.set_line_width(0.3)
        self.line(self.l_margin, self.get_y(), self.w - self.r_margin, self.get_y())
        self.ln(6)

    def footer(self):
        self.set_y(-14)
        self.set_draw_color(220, 225, 235)
        self.set_line_width(0.3)
        self.line(self.l_margin, self.get_y(), self.w - self.r_margin, self.get_y())
        self.ln(2)
        self.set_font("Helvetica", "I", 8)
        self.set_text_color(140, 145, 160)
        self.cell(0, 6, f"Created with Kizora AI  |  Page {self.page_no()}", align="C")


def _minimal_raw_pdf(title: str, lines: list[str]) -> bytes:
    """Zero-dependency pure-Python valid PDF-1.4 fallback if fpdf2 is unavailable."""
    safe_lines = [_safe_latin1(title)] + [_safe_latin1(ln) for ln in lines[:45]]
    stream_parts = ["BT", "/F1 12 Tf", "50 780 Td", "15 TL"]
    for idx, ln in enumerate(safe_lines):
        esc = ln.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")[:95]
        if idx == 0:
            stream_parts.append(f"/F1 16 Tf ({esc}) Tj /F1 10 Tf T* T*")
        else:
            stream_parts.append(f"({esc}) Tj T*")
    stream_parts.append("ET")
    stream_bytes = "\n".join(stream_parts).encode("latin-1", "replace")
    objs = [
        b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n",
        b"2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj\n",
        b"3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >> endobj\n",
        f"4 0 obj << /Length {len(stream_bytes)} >>\nstream\n".encode() + stream_bytes + b"\nendstream\nendobj\n",
        b"5 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> endobj\n",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for o in objs:
        offsets.append(len(out))
        out.extend(o)
    xref_pos = len(out)
    out.extend(f"xref\n0 {len(objs)+1}\n0000000000 65535 f \n".encode())
    for off in offsets:
        out.extend(f"{off:010d} 00000 n \n".encode())
    out.extend(f"trailer << /Size {len(objs)+1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode())
    return bytes(out)


def generate_pdf_document(
    title: str,
    content: str = "",
    sections: list[dict] = None,
    table_rows: list[list[str]] = None,
    table_headers: list[str] = None,
    filename: str = None,
) -> dict:
    """Generate a clean, high-precision PDF document in memory."""
    clean_title = _safe_latin1(title or "Kizora Document")
    safe_fname = re.sub(r"[^a-zA-Z0-9_-]+", "_", (filename or title or "document").lower()).strip("_") + ".pdf"
    if not _HAS_FPDF:
        lines = [content or ""]
        for r in (table_rows or []):
            lines.append(" | ".join(str(c) for c in r))
        for s in (sections or []):
            lines.append(f"{s.get('title', '')}: {s.get('content', '')}")
        pdf_bytes = _minimal_raw_pdf(clean_title, lines)
        return {"ok": True, "filename": safe_fname, "bytes": pdf_bytes, "size": len(pdf_bytes), "title": clean_title}

    pdf = KizoraDocumentPDF(clean_title)
    pdf.add_page()

    # Title
    pdf.set_font("Helvetica", "B", 20)
    pdf.set_text_color(25, 30, 45)
    pdf.multi_cell(0, 10, clean_title, new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.ln(3)

    # Subtitle or intro content
    if content:
        pdf.set_font("Helvetica", "", 10.5)
        pdf.set_text_color(70, 75, 90)
        clean_content = _safe_latin1(content)
        pdf.multi_cell(0, 5.5, clean_content, new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        pdf.ln(4)

    # Optional Structured Table (e.g., Routine / Timetable / Comparison)
    if table_rows:
        headers = table_headers or ["Time", "Activity", "Focus & Notes"]
        clean_headers = [_safe_latin1(h) for h in headers]
        pdf.set_font("Helvetica", "B", 9.5)
        pdf.set_fill_color(238, 242, 250)
        pdf.set_text_color(30, 40, 60)
        pdf.set_draw_color(210, 218, 235)

        # Calculate widths proportionally across available width (approx 190mm)
        col_count = len(clean_headers)
        if col_count == 2:
            widths = [55, 135]
        elif col_count == 3:
            widths = [40, 65, 85]
        elif col_count == 4:
            widths = [35, 50, 60, 45]
        else:
            w_each = 190 / col_count
            widths = [w_each] * col_count

        for i, h in enumerate(clean_headers):
            pdf.cell(widths[i], 8, h, border=1, fill=True, align="L")
        pdf.ln(8)

        pdf.set_font("Helvetica", "", 9)
        pdf.set_text_color(50, 55, 70)
        fill = False
        for row in table_rows:
            fill = not fill
            pdf.set_fill_color(248, 250, 254) if fill else pdf.set_fill_color(255, 255, 255)
            # Find max height
            rendered = [_safe_latin1(str(c)) for c in row]
            for i, val in enumerate(rendered[:len(widths)]):
                pdf.cell(widths[i], 7.5, val[:45], border=1, fill=True, align="L")
            pdf.ln(7.5)
        pdf.ln(5)

    # Additional Sections
    if sections:
        for sec in sections:
            sec_title = _safe_latin1(sec.get("title", ""))
            sec_body = _safe_latin1(sec.get("content", ""))
            if sec_title:
                pdf.set_font("Helvetica", "B", 12)
                pdf.set_text_color(35, 45, 65)
                pdf.cell(0, 8, sec_title, new_x=XPos.LMARGIN, new_y=YPos.NEXT)
            if sec_body:
                pdf.set_font("Helvetica", "", 10)
                pdf.set_text_color(70, 75, 90)
                pdf.multi_cell(0, 5.5, sec_body, new_x=XPos.LMARGIN, new_y=YPos.NEXT)
                pdf.ln(3)

    buf = io.BytesIO()
    pdf.output(buf)
    pdf_bytes = buf.getvalue()

    base_name = re.sub(r"\.pdf$", "", filename or title or "document", flags=re.I)
    safe_fname = (re.sub(r"[^a-zA-Z0-9_-]+", "_", base_name.lower()).strip("_") or "kizora_document") + ".pdf"
    return {
        "ok": True,
        "filename": safe_fname,
        "bytes": pdf_bytes,
        "size": len(pdf_bytes),
        "title": clean_title,
    }


def generate_text_file(filename: str, content: str, title: str = "") -> dict:
    """Create a downloadable code/markdown/csv/json/html/text file in memory."""
    raw_name = (filename or "kizora_note.txt").strip()
    if "." not in raw_name:
        raw_name += ".txt"
    stem, ext = raw_name.rsplit(".", 1)
    safe_stem = re.sub(r"[^a-zA-Z0-9_-]+", "_", stem.lower()).strip("_") or "kizora_file"
    safe_ext = re.sub(r"[^a-zA-Z0-9]+", "", ext.lower())[:8] or "txt"
    safe_fname = f"{safe_stem}.{safe_ext}"
    data = (content or "").encode("utf-8")
    return {
        "ok": True,
        "filename": safe_fname,
        "bytes": data,
        "size": len(data),
        "title": title or safe_fname,
    }


def create_daily_routine_pdf(routine_type: str = "Daily Master Routine") -> dict:
    """Pre-built optimized daily master routine PDF."""
    table = [
        ["06:00 - 07:00", "Morning Ritual & Hydration", "Water, 30m exercise, mindfulness"],
        ["07:00 - 08:30", "Nutritious Breakfast & Prep", "High-protein meal, review priorities"],
        ["08:30 - 12:30", "Deep Work Block 1", "Core coding, architecture, zero distractions"],
        ["12:30 - 13:30", "Healthy Lunch & Walk", "Screen-free walk and mental reset"],
        ["13:30 - 17:00", "Deep Work Block 2 & Comms", "Implementation, testing, key messages"],
        ["17:00 - 18:30", "Fitness & Movement", "Gym / sports / cardio session"],
        ["18:30 - 20:30", "Dinner & Downtime", "Family, hobbies, leisure"],
        ["20:30 - 22:00", "Learning & Tomorrow's Plan", "Read 20 pages, set tomorrow's top 3 tasks"],
        ["22:00 - 22:30", "Wind Down & Sleep", "Dark room, 7.5 - 8 hours sleep target"],
    ]
    return generate_pdf_document(
        title=routine_type or "Daily Master Routine",
        content="A balanced, high-performance daily timetable structured for deep focus, physical wellness, and sustainable productivity.",
        table_headers=["Time Slot", "Activity", "Focus & Guidelines"],
        table_rows=table,
        sections=[
            {"title": "Core Rules For Peak Consistency", "content": "1. Guard your deep work blocks from notifications.\n2. Keep hydration steady (3L+ daily).\n3. End each workday by clearing open loops."},
        ],
        filename="daily_routine.pdf",
    )
