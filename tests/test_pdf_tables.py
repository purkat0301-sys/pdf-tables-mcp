import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from pdf_tables_mcp.cli import main
from pdf_tables_mcp.mcp import ToolError
from pdf_tables_mcp.tools import Sandbox, build

ROOT = Path(__file__).resolve().parents[1]
INV = ROOT / "examples" / "invoices"


@pytest.fixture
def srv():
    return build(Sandbox([INV]))


def call(srv, name, **kw):
    return srv.tools[name][1](**kw)


def test_list_and_extract(srv):
    files = [f["file"] for f in call(srv, "list_pdfs")["files"]]
    assert files == ["acme_0917.pdf", "bad_total_0042.pdf", "sample_invoice.pdf", "sample_statement.pdf"]
    r = call(srv, "extract_pdf", path="sample_invoice.pdf")
    assert r["invoice_no"] == "INV-2026-0142" and r["total"] == 63.84 and r["validation_ok"]
    assert [ln["amount"] for ln in r["lines"]] == [45.0, 12.0]
    s = call(srv, "extract_pdf", path="sample_statement.pdf")
    assert s["doc_type"] == "bank_statement" and s["closing_balance"] == 1050.0


def test_folder_summary_flags_mismatch(srv):
    r = call(srv, "extract_folder")
    assert r["count"] == 4 and r["invoice_totals"] == {"EUR": 145.18, "USD": 128.44}
    assert [f["file"] for f in r["flagged"]] == ["bad_total_0042.pdf"]
    assert "61.6" in r["flagged"][0]["issues"][0]
    assert r["mismatch"] == []
    assert next(d["status"] for d in r["documents"] if d["file"] == "bad_total_0042.pdf") == "NEEDS_REVIEW"


def test_invoice_lines(srv):
    r = call(srv, "invoice_lines")
    assert r["row_count"] == 6
    assert r["rows"][0][:5] == ["acme_0917.pdf", "AC-0917", "Acme Packaging GmbH", "EUR", "Mailer box S"]


@pytest.mark.parametrize("path", ["../../README.md", "/etc/passwd", "../invoices/../../pyproject.toml"])
def test_sandbox_blocks_escape(srv, path):
    with pytest.raises(ToolError, match="outside"):
        call(srv, "extract_pdf", path=path)


def test_symlink_escape_blocked(tmp_path):
    (tmp_path / "root").mkdir()
    (tmp_path / "secret.pdf").write_bytes(b"%PDF-1.4")
    (tmp_path / "root" / "link.pdf").symlink_to(tmp_path / "secret.pdf")
    s = build(Sandbox([tmp_path / "root"]))
    with pytest.raises(ToolError, match="outside"):
        call(s, "extract_pdf", path="link.pdf")
    assert call(s, "list_pdfs")["count"] == 0


def test_scan_without_text_and_broken_pdf(tmp_path):
    from fpdf import FPDF
    pdf = FPDF()
    pdf.add_page()
    pdf.output(str(tmp_path / "scan.pdf"))
    (tmp_path / "broken.pdf").write_bytes(b"not a pdf at all")
    s = build(Sandbox([tmp_path]))
    r = call(s, "extract_pdf", path="scan.pdf")
    assert r["error"] == "no_text_layer" and "OCR" in r["message"] and "apify" not in r["message"].lower()
    folder = call(s, "extract_folder")
    failed = {f["file"]: f for f in folder["failed"]}
    assert set(failed) == {"broken.pdf", "scan.pdf"} and folder["documents"] == []
    assert failed["scan.pdf"]["error"] == "no_text_layer" and "OCR" in failed["scan.pdf"]["message"]


def test_mcp_errors_are_tool_errors(srv):
    r = srv.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                    "params": {"name": "extract_pdf", "arguments": {"path": "nope.pdf"}}})
    assert r["result"]["isError"] and "not found" in r["result"]["content"][0]["text"]


def test_stdio_handshake():
    env = {**os.environ, "PYTHONPATH": os.pathsep.join([str(ROOT / "src"), os.environ.get("PYTHONPATH", "")])}
    msgs = [{"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}},
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
            {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "extract_folder", "arguments": {}}}]
    out = subprocess.run([sys.executable, "-m", "pdf_tables_mcp", str(INV)], input="\n".join(map(json.dumps, msgs)) + "\n",
                         capture_output=True, text=True, env=env, timeout=60)
    replies = [json.loads(x) for x in out.stdout.splitlines()]
    assert [t["name"] for t in replies[1]["result"]["tools"]] == ["list_pdfs", "extract_pdf", "extract_folder", "find_duplicates", "invoice_lines"]
    assert replies[2]["result"]["structuredContent"]["count"] == 4


def test_cli(capsys):
    assert main([str(INV), "--scan"]) == 1
    out = capsys.readouterr().out
    assert "NEEDS_REVIEW" in out and "EUR 145.18, USD 128.44" in out and "flagged: 1" in out
    assert main([str(INV), "--call", "extract_pdf", "--args", '{"path": "acme_0917.pdf"}']) == 0
    assert json.loads(capsys.readouterr().out)["total"] == 145.18
    assert main(["/no/such/dir"]) == 2


def test_no_rows_is_its_own_class(tmp_path):
    from fpdf import FPDF
    pdf = FPDF()
    pdf.add_page()
    pdf.set_font("Helvetica", size=12)
    for line in ["INVOICE", "Invoice No: NR-0001", "Date: 2026-11-01", "Thank you for your business.",
                 "Total due: 99.00 USD"]:
        pdf.cell(0, 8, line, new_x="LMARGIN", new_y="NEXT")
    pdf.output(str(tmp_path / "no_table.pdf"))
    s = build(Sandbox([tmp_path]))
    r = call(s, "extract_pdf", path="no_table.pdf")
    assert r["status"] == "NO_ROWS" and r["validation_ok"] is False and "not fully extracted" in r["note"]
    assert r["total"] == 99.0
    folder = call(s, "extract_folder")
    assert folder["no_rows"] == [{"file": "no_table.pdf", "doc_type": "invoice"}]
    assert folder["flagged"] == []
    assert folder["documents"][0]["status"] == "NO_ROWS"
    assert main([str(tmp_path), "--scan"]) == 1


def test_needs_review_status(srv):
    r = call(srv, "extract_pdf", path="bad_total_0042.pdf")
    assert r["status"] == "NEEDS_REVIEW" and r["validation_ok"] is False
    assert r.get("amount_due") in (None, r.get("total"))
    folder = call(srv, "extract_folder")
    assert all(f["file"] != "bad_total_0042.pdf" for f in folder["no_rows"])
    assert all(f["file"] != "bad_total_0042.pdf" for f in folder["mismatch"])


def _cii(number="INV-2026-0142", date="20261015", total="63.84", subtotal="57.00", currency="USD"):
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<rsm:CrossIndustryInvoice xmlns:rsm="urn:un:unece:uncefact:data:standard:CrossIndustryInvoice:100"
 xmlns:ram="urn:un:unece:uncefact:data:standard:ReusableAggregateBusinessInformationEntity:100"
 xmlns:udt="urn:un:unece:uncefact:data:standard:UnqualifiedDataType:100">
 <rsm:ExchangedDocument><ram:ID>{number}</ram:ID><ram:TypeCode>380</ram:TypeCode>
  <ram:IssueDateTime><udt:DateTimeString format="102">{date}</udt:DateTimeString></ram:IssueDateTime></rsm:ExchangedDocument>
 <rsm:SupplyChainTradeTransaction><ram:ApplicableHeaderTradeSettlement><ram:InvoiceCurrencyCode>{currency}</ram:InvoiceCurrencyCode>
  <ram:SpecifiedTradeSettlementHeaderMonetarySummation><ram:TaxBasisTotalAmount>{subtotal}</ram:TaxBasisTotalAmount>
  <ram:GrandTotalAmount>{total}</ram:GrandTotalAmount></ram:SpecifiedTradeSettlementHeaderMonetarySummation>
 </ram:ApplicableHeaderTradeSettlement></rsm:SupplyChainTradeTransaction></rsm:CrossIndustryInvoice>""".encode()


def test_mismatch_status_when_xml_disagrees(tmp_path):
    from io import BytesIO
    from pypdf import PdfReader, PdfWriter
    writer = PdfWriter()
    writer.append(PdfReader(str(INV / "sample_invoice.pdf")))
    writer.add_attachment("factur-x.xml", _cii(total="70.00"))
    buf = BytesIO()
    writer.write(buf)
    (tmp_path / "hybrid.pdf").write_bytes(buf.getvalue())
    s = build(Sandbox([tmp_path]))
    r = call(s, "extract_pdf", path="hybrid.pdf")
    assert r["status"] == "MISMATCH" and r["validation_ok"] is False
    assert r["xml_mismatch"] == {"total": {"page": 63.84, "xml": 70.0}}
    assert "disagrees with the printed page" in r["note"]
    assert any("disagrees with the printed page on total" in i for i in r["validation_issues"])
    folder = call(s, "extract_folder")
    assert [f["file"] for f in folder["mismatch"]] == ["hybrid.pdf"]
    assert folder["flagged"] == [] and folder["no_rows"] == []
    assert folder["documents"][0]["status"] == "MISMATCH"
    assert main([str(tmp_path), "--scan"]) == 1


def test_amount_due_is_returned_when_it_differs_from_total(tmp_path):
    from fpdf import FPDF
    pdf = FPDF()
    pdf.add_page()
    pdf.set_font("Helvetica", size=11)
    for line in [
        "INVOICE",
        "Invoice No: 9001",
        "Invoice Date: 2024-01-10",
        "",
        "Description              Qty    Unit Price     Amount",
        "Consulting                 1        100.00     100.00",
        "",
        "Subtotal                                       100.00",
        "VAT 10%                                         10.00",
        "Invoice Total                                  110.00",
        "Paid                                            50.00",
        "Amount Due                                      60.00 USD",
    ]:
        pdf.cell(0, 7, line, new_x="LMARGIN", new_y="NEXT")
    pdf.output(str(tmp_path / "due.pdf"))
    s = build(Sandbox([tmp_path]))
    r = call(s, "extract_pdf", path="due.pdf")
    assert r["total"] == 110.0, r
    assert r["amount_due"] == 60.0, r
    folder = call(s, "extract_folder")
    assert folder["documents"][0]["amount_due"] == 60.0
    assert folder["documents"][0]["total"] == 110.0
