"""Render drafted letters into one print-ready PDF (one letter per page)."""
from __future__ import annotations

from datetime import date
from pathlib import Path

from fpdf import FPDF

from src.config import OUTREACH_DIR
from src.outreach.letters import return_address


def build_pdf(letters: list[dict]) -> Path:
    """letters: [{owner, mail_lines: [..], body}] -> path to the PDF."""
    pdf = FPDF(format="Letter", unit="mm")
    pdf.set_auto_page_break(auto=True, margin=20)
    ret = [x for x in return_address() if x]

    for item in letters:
        pdf.add_page()
        pdf.set_font("Helvetica", size=10)
        for line in ret:
            pdf.cell(0, 5, line, ln=1)
        pdf.ln(6)
        pdf.cell(0, 5, date.today().strftime("%B %d, %Y"), ln=1)
        pdf.ln(6)
        pdf.set_font("Helvetica", size=11)
        pdf.cell(0, 5, item.get("owner") or "", ln=1)
        for line in item.get("mail_lines", []):
            if line:
                pdf.cell(0, 5, line, ln=1)
        pdf.ln(8)
        pdf.set_font("Helvetica", size=11)
        for para in item["body"].split("\n"):
            pdf.multi_cell(0, 6, para.encode("latin-1", "replace").decode("latin-1"))
            pdf.ln(1)

    OUTREACH_DIR.mkdir(parents=True, exist_ok=True)
    out = OUTREACH_DIR / f"letters_{date.today().isoformat()}.pdf"
    pdf.output(str(out))
    return out
