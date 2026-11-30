import shutil
from pathlib import Path

import pytest

from pdf_tables_mcp.cli import main
from pdf_tables_mcp.duplicates import extra_copies, find_duplicates, norm_number, norm_seller
from pdf_tables_mcp.tools import Sandbox, build

INV = Path(__file__).resolve().parents[1] / "examples" / "invoices"


def doc(file, seller="Acme Packaging GmbH", no="AC-0917", date="2026-11-03", total=145.18, cur="EUR", sha=None,
        doc_type="invoice"):
    return {"file": file, "doc_type": doc_type, "seller": seller, "invoice_no": no, "invoice_date": date,
            "total": total, "currency": cur, "sha256": sha}


def test_normalizers():
    assert norm_seller("ACME Packaging GmbH.") == norm_seller("Acme  packaging") == "acme packaging"
    assert norm_seller("ТОО Альфа") == "тоо альфа"          # legal form only stripped at the end
    assert norm_seller("Steppe Trading LLP") == "steppe trading"
    assert norm_number("INV-0042") == norm_number("inv 42") == norm_number("INV_042") == "INV42"
    assert norm_number("INV-2026-0142") == norm_number("INV 2026/142")
    assert norm_number("INV-2026-0142") != norm_number("INV-2026-0143")
    assert norm_number("A10") != norm_number("A1")
    assert norm_number(None) == "" and norm_seller("") == ""


def test_groups_by_kind():
    docs = [
        doc("a.pdf", sha="x"), doc("a_copy.pdf", sha="x"),                       # identical bytes
        doc("b.pdf", seller="ACME Packaging", no="AC 917", sha="y"),              # same seller + number as a.pdf
        doc("c.pdf", no="AC-0918", date="2026-12-03", sha="z1"),
        doc("d.pdf", no="AC-0919", date="2026-12-03", sha="z2"),                 # same amount/date as c.pdf
        doc("e.pdf", seller="Other Ltd", no="AC-0917", sha="w"),                  # same number, other seller
        doc("s.pdf", doc_type="bank_statement", sha="x"),                        # statements ignored
    ]
    groups = find_duplicates(docs)
    assert [(g["kind"], g["files"]) for g in groups] == [
        ("same_file", ["a.pdf", "a_copy.pdf"]),
        ("same_number", ["a.pdf", "b.pdf"]),
        ("same_amount_date", ["c.pdf", "d.pdf"]),
    ]
    assert extra_copies(groups) == {"a_copy.pdf", "b.pdf"}


def test_amount_date_group_explained_by_number_is_dropped():
    groups = find_duplicates([doc("a.pdf", sha="1"), doc("b.pdf", no="AC0917", sha="2")])
    assert [g["kind"] for g in groups] == ["same_number"]


def test_missing_fields_never_match():
    docs = [doc("a.pdf", seller=None, sha="1"), doc("b.pdf", seller=None, sha="2"),
            doc("c.pdf", no=None, total=None, sha="3"), doc("d.pdf", no=None, total=None, sha="4")]
    assert find_duplicates(docs) == []


def test_clean_example_folder_has_no_duplicates():
    res = build(Sandbox([INV])).tools["extract_folder"][1]()
    assert res["duplicates"] == [] and "invoice_totals_with_duplicates" not in res


@pytest.fixture
def dup_folder(tmp_path):
    fpdf = pytest.importorskip("fpdf")
    for name in ("acme_0917.pdf", "sample_invoice.pdf"):
        shutil.copy(INV / name, tmp_path / name)
    shutil.copy(INV / "acme_0917.pdf", tmp_path / "acme_0917 (1).pdf")       # saved twice

    def write(name, lines):
        pdf = fpdf.FPDF(format="A4")
        pdf.set_margins(20, 20, 20)
        pdf.add_page()
        for text in lines:
            pdf.set_font("Helvetica", size=11)
            pdf.cell(0, 7, text, new_x="LMARGIN", new_y="NEXT")
        pdf.output(str(tmp_path / name))

    body = ["Description                Qty    Unit Price     Amount",
            "Flyers A5                 1000          0.04      40.00", "",
            "Subtotal                                          40.00",
            "VAT 10%                                            4.00",
            "Total                                             44.00 USD"]
    # the same invoice re-sent as a new PDF with a slightly different number format
    write("qp_0042.pdf", ["INVOICE", "Invoice No: QP-0042", "Invoice Date: 2026-11-10",
                          "Seller: Quick Print Ltd", "Buyer: Steppe Trading LLP", *body])
    write("qp_42_resent.pdf", ["INVOICE", "Invoice No: QP-042", "Invoice Date: 2026-11-10",
                               "Seller: QUICK PRINT LTD.", "Buyer: Steppe Trading LLP", "Resent copy", *body])
    return tmp_path


def test_folder_tools_report_duplicates_and_dedupe_totals(dup_folder):
    srv = build(Sandbox([dup_folder]))
    res = srv.tools["extract_folder"][1]()
    kinds = {(g["kind"], tuple(g["files"])) for g in res["duplicates"]}
    assert ("same_file", ("acme_0917 (1).pdf", "acme_0917.pdf")) in kinds
    assert ("same_number", ("qp_0042.pdf", "qp_42_resent.pdf")) in kinds
    assert res["invoice_totals"] == {"EUR": 145.18, "USD": 107.84}       # 63.84 + 44.00, each counted once
    assert res["invoice_totals_with_duplicates"] == {"EUR": 290.36, "USD": 151.84}
    only = srv.tools["find_duplicates"][1]()
    assert only["duplicates"] == res["duplicates"] and only["invoices_checked"] == 5


def test_scan_lists_duplicates_and_exits_1(dup_folder, capsys):
    assert main([str(dup_folder), "--scan"]) == 1
    out = capsys.readouterr().out
    assert "duplicates: 2" in out
    assert "DUPLICATE (identical file): acme_0917 (1).pdf, acme_0917.pdf" in out
    assert "DUPLICATE (same seller + number): qp_0042.pdf, qp_42_resent.pdf" in out
    assert "with every copy: EUR 290.36, USD 151.84" in out
