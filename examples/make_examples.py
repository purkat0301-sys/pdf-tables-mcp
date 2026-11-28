"""Generate the extra synthetic invoices in examples/invoices (needs fpdf2)."""
from pathlib import Path

from fpdf import FPDF

OUT = Path(__file__).parent / "invoices"


def write(name, lines):
    pdf = FPDF(format="A4")
    pdf.set_margins(20, 20, 20)
    pdf.add_page()
    for style, text in lines:
        pdf.set_font("Helvetica", style=style, size=14 if style == "B" else 11)
        if text:
            pdf.cell(0, 7, text, new_x="LMARGIN", new_y="NEXT")
        else:
            pdf.ln(7)
    pdf.output(str(OUT / name))


write("acme_0917.pdf", [
    ("B", "INVOICE"), ("", ""), ("", "Invoice No: AC-0917"), ("", "Invoice Date: 2026-11-03"), ("", ""),
    ("", "Seller: Acme Packaging GmbH"), ("", "Buyer: Steppe Trading LLP"), ("", ""),
    ("", "Description                Qty    Unit Price     Amount"),
    ("", "Mailer box S               200          0.35      70.00"),
    ("", "Mailer box M               100          0.52      52.00"), ("", ""),
    ("", "Subtotal                                         122.00"),
    ("", "VAT 19%                                           23.18"),
    ("", "Total                                            145.18 EUR")])
write("bad_total_0042.pdf", [
    ("B", "INVOICE"), ("", ""), ("", "Invoice No: BT-0042"), ("", "Invoice Date: 2026-11-10"), ("", ""),
    ("", "Seller: Quick Print Ltd"), ("", "Buyer: Steppe Trading LLP"), ("", ""),
    ("", "Description                Qty    Unit Price     Amount"),
    ("", "Flyers A5                 1000          0.04      40.00"),
    ("", "Stickers                   500          0.03      15.00"), ("", ""),
    ("", "Subtotal                                          55.00"),
    ("", "VAT 12%                                            6.60"),
    ("", "Total                                             64.60 USD")])
print("ok")
