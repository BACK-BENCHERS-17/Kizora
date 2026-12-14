"""Kizora AI PDF Generator: high-speed, serverless-safe document and routine PDF generator."""

import io
import re
from datetime import datetime, timezone
from fpdf import FPDF
from fpdf.enums import XPos, YPos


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

    safe_fname = re.sub(r"[^a-zA-Z0-9_-]+", "_", (filename or title or "document").lower()).strip("_") + ".pdf"
    return {
        "ok": True,
        "filename": safe_fname,
        "bytes": pdf_bytes,
        "size": len(pdf_bytes),
        "title": clean_title,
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
