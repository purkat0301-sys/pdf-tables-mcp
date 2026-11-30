"""Extraction tools with a folder sandbox, built on invoice-pdf-extractor."""
from __future__ import annotations

import hashlib
from collections import defaultdict
from pathlib import Path

from invoice_pdf_extractor.extract import ExtractError, extract_path

from . import __version__
from .duplicates import extra_copies, find_duplicates
from .mcp import Server, ToolError

MAX_BYTES = 25 * 1024 * 1024
MAX_FILES = 200
NO_TEXT = ("No selectable text found (probably a scan or photo). This server reads digital text-layer PDFs only; "
           "run OCR first (for example ocrmypdf) and try again.")
SUMMARY_KEYS = ("doc_type", "status", "invoice_no", "invoice_date", "seller", "buyer", "currency", "subtotal", "vat", "total",
                "amount_due", "account_holder", "opening_balance", "closing_balance")


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


class Sandbox:
    def __init__(self, roots):
        self.roots = [Path(r).expanduser().resolve() for r in roots] or [Path.cwd().resolve()]

    def resolve(self, path: str | None, want_dir: bool = False) -> Path:
        p = Path(path or ".").expanduser()
        p = (p if p.is_absolute() else self.roots[0] / p).resolve()
        if not any(p == r or p.is_relative_to(r) for r in self.roots):
            raise ToolError(f"{path!r} is outside the allowed folders: {', '.join(map(str, self.roots))}")
        if not p.exists():
            raise ToolError(f"not found: {path}")
        if want_dir and not p.is_dir():
            raise ToolError(f"not a folder: {path}")
        if not want_dir and not p.is_file():
            raise ToolError(f"not a file: {path}")
        return p

    def rel(self, p: Path) -> str:
        for r in self.roots:
            if p.is_relative_to(r):
                return str(p.relative_to(r)) if len(self.roots) == 1 else str(p)
        return str(p)

    def pdfs(self, folder: str | None, recursive: bool) -> list[Path]:
        d = self.resolve(folder, want_dir=True)
        files = sorted(f for f in (d.rglob("*") if recursive else d.iterdir())
                       if f.is_file() and f.suffix.lower() == ".pdf" and f.resolve().is_relative_to(d))
        if len(files) > MAX_FILES:
            raise ToolError(f"{len(files)} PDFs found; the limit per call is {MAX_FILES}. Use a smaller folder.")
        return files


def extract_one(sb: Sandbox, p: Path, doc_type: str = "auto", password: str | None = None) -> dict:
    if p.stat().st_size > MAX_BYTES:
        return {"file": sb.rel(p), "error": "too_large", "message": f"file is over {MAX_BYTES // 2**20} MB"}
    try:
        r = extract_path(p, doc_type=doc_type, password=password)
    except ExtractError as e:
        return {"file": sb.rel(p), "error": e.code, "message": e.message}
    r.pop("source", None)
    if r.get("error") == "no_text_layer":
        r["message"] = NO_TEXT
    if not r.get("error"):
        # ok | NO_ROWS | NEEDS_REVIEW | MISMATCH (embedded XML disagrees with the printed page)
        r.setdefault("status", "ok" if r.get("validation_ok") else "NEEDS_REVIEW")
        if r["status"] == "NO_ROWS":
            r["note"] = ("No line items or transactions were found. The header fields may still be filled in, "
                         "but this document was not fully extracted; check it by hand.")
        elif r["status"] == "MISMATCH":
            r["note"] = ("The embedded e-invoice XML (ZUGFeRD / Factur-X / UBL) disagrees with the printed page. "
                         "Both values are in xml_mismatch; check the document by hand.")
    return {"file": sb.rel(p), **r}


def build(sb: Sandbox) -> Server:
    srv = Server("pdf-tables-mcp", __version__,
                 "Reads invoice and bank-statement PDFs from the allowed folders. Use list_pdfs, then extract_folder "
                 "for an overview or extract_pdf for one document. Paths are relative to the first allowed folder.")
    doc_type = {"type": "string", "enum": ["auto", "invoice", "bank_statement"], "default": "auto"}
    folder = {"type": "string", "description": "folder relative to the allowed root (default: root)"}

    @srv.tool("list_pdfs", "List PDF files in an allowed folder.",
              {"type": "object", "properties": {"folder": folder, "recursive": {"type": "boolean", "default": False}},
               "additionalProperties": False})
    def list_pdfs(folder=None, recursive=False):
        files = sb.pdfs(folder, recursive)
        return {"files": [{"file": sb.rel(f), "bytes": f.stat().st_size} for f in files], "count": len(files)}

    @srv.tool("extract_pdf", "Extract one invoice or bank statement: header fields, line items or transactions, "
                             "and arithmetic checks (line sums, subtotal + VAT = total, running balances). "
                             "status is ok, NO_ROWS (no line items or transactions found), NEEDS_REVIEW (a check failed) or MISMATCH (embedded XML disagrees with the printed page).",
              {"type": "object", "properties": {"path": {"type": "string"}, "doc_type": doc_type,
                                                 "password": {"type": "string", "description": "for encrypted PDFs"}},
               "required": ["path"], "additionalProperties": False})
    def extract_pdf(path, doc_type="auto", password=None):
        return extract_one(sb, sb.resolve(path), doc_type, password)

    @srv.tool("extract_folder", "Extract every PDF in a folder and return one summary row per document, totals per "
                                "currency, the documents whose numbers do not add up (flagged) and the documents "
                                "where no line items or transactions were found (no_rows), the documents whose embedded e-invoice XML disagrees with the printed page (mismatch), "
                                "and possible duplicate invoices (duplicates: same_file, same_number or same_amount_date). "
                                "invoice_totals leave out extra copies from same_file and same_number groups.",
              {"type": "object", "properties": {"folder": folder, "recursive": {"type": "boolean", "default": False},
                                                 "doc_type": doc_type}, "additionalProperties": False})
    def extract_folder(folder=None, recursive=False, doc_type="auto"):
        rows, totals, flagged, no_rows, mismatch, failed = [], defaultdict(float), [], [], [], []
        raw_totals = defaultdict(float)
        hashes = {}
        for f in sb.pdfs(folder, recursive):
            r = extract_one(sb, f, doc_type)
            if r.get("error"):
                failed.append({"file": r["file"], "error": r["error"], "message": r.get("message", "")})
                continue
            row = {"file": r["file"], **{k: r[k] for k in SUMMARY_KEYS if r.get(k) is not None},
                   "items": len(r.get("lines") or r.get("transactions") or []),
                   "validation_ok": r.get("validation_ok"), "issues": r.get("validation_issues") or []}
            rows.append(row)
            hashes[row["file"]] = sha256_file(f)
            if r["status"] == "NO_ROWS":
                no_rows.append({"file": r["file"], "doc_type": r.get("doc_type")})
            elif r["status"] == "MISMATCH":
                mismatch.append({"file": r["file"], "issues": row["issues"],
                                 "xml_mismatch": r.get("xml_mismatch")})
            elif not r.get("validation_ok"):
                flagged.append({"file": r["file"], "issues": row["issues"]})
        duplicates = find_duplicates([{**row, "sha256": hashes.get(row["file"])} for row in rows])
        skip = extra_copies(duplicates)
        for row in rows:
            if row.get("doc_type") == "invoice" and row.get("total") is not None:
                cur = row.get("currency") or "unknown"
                raw_totals[cur] += row["total"]
                if row["file"] not in skip:
                    totals[cur] += row["total"]
        out = {"documents": rows, "invoice_totals": {k: round(v, 2) for k, v in sorted(totals.items())},
               "flagged": flagged, "no_rows": no_rows, "mismatch": mismatch, "duplicates": duplicates,
               "failed": failed, "count": len(rows) + len(failed)}
        if skip:
            out["invoice_totals_with_duplicates"] = {k: round(v, 2) for k, v in sorted(raw_totals.items())}
        return out

    @srv.tool("find_duplicates", "Find possible duplicate invoices in a folder before they are paid twice: "
                                 "same_file (byte-identical PDFs), same_number (same seller and invoice number, "
                                 "ignoring case, punctuation, legal-form suffixes and leading zeros) and "
                                 "same_amount_date (same seller, total, currency and date with a different number; "
                                 "a hint only, recurring fees can match).",
              {"type": "object", "properties": {"folder": folder, "recursive": {"type": "boolean", "default": False}},
               "additionalProperties": False})
    def find_duplicates_tool(folder=None, recursive=False):
        res = extract_folder(folder, recursive)
        return {"duplicates": res["duplicates"], "invoices_checked":
                sum(d.get("doc_type") == "invoice" for d in res["documents"]), "failed": res["failed"]}

    @srv.tool("invoice_lines", "Return all invoice line items from a folder as one flat table "
                               "(file, invoice_no, seller, currency, description, qty, unit_price, amount).",
              {"type": "object", "properties": {"folder": folder, "recursive": {"type": "boolean", "default": False}},
               "additionalProperties": False})
    def invoice_lines(folder=None, recursive=False):
        cols = ["file", "invoice_no", "seller", "currency", "description", "qty", "unit_price", "amount", "ok"]
        out = []
        for f in sb.pdfs(folder, recursive):
            r = extract_one(sb, f, "auto")
            if r.get("doc_type") != "invoice":
                continue
            for ln in r.get("lines") or []:
                out.append([r["file"], r.get("invoice_no"), r.get("seller"), r.get("currency"), ln.get("description"),
                            ln.get("qty"), ln.get("unit_price"), ln.get("amount"), ln.get("ok")])
        return {"columns": cols, "rows": out, "row_count": len(out)}

    return srv
