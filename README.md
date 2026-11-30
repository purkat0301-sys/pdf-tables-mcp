> **Want your AI agent to read a folder of supplier invoices or bank statements and tell you what doesn't add up? Start here.**
> pdf-tables-mcp gives Claude, Cursor or any MCP client five read-only tools that turn text-layer invoice and statement PDFs into checked, structured data, without uploading anything.

<div align="center">

# pdf-tables-mcp

**Invoice and bank-statement PDFs to structured, arithmetic-checked data for AI agents. Local and sandboxed.**

[![CI](https://github.com/purkat0301-sys/pdf-tables-mcp/actions/workflows/ci.yml/badge.svg)](https://github.com/purkat0301-sys/pdf-tables-mcp/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-3776AB.svg)](pyproject.toml)

<img src="docs/demo.png" alt="pdf-tables-mcp scanning a folder of invoices and flagging a mismatch" width="900">

<sub>Real output of <code>pdf-tables-mcp examples/invoices --scan</code>: the same data the agent gets from <code>extract_folder</code>. The example PDFs are synthetic.</sub>

</div>

---

## Why

Asking a chat model to "read these invoices" usually means uploading PDFs and hoping the numbers it reads back are the ones on the page.
This server does the reading with a deterministic parser on your machine, checks the arithmetic (line amounts, subtotal + VAT = total, running bank balances) and hands the agent clean JSON plus a list of what failed the checks. The agent then does what it is good at: explaining, comparing and drafting the follow-up.

## Features

- 🧾 **Invoices**: number, date, seller, buyer, currency, subtotal, VAT, total, amount due (when it differs from the total) and line items (description, qty, unit price, amount)
- 🏦 **Bank statements**: account holder, account, period, opening / closing balance, transactions with debit, credit and balance
- ✅ **Arithmetic checks** on every document; mismatches come back as readable issues, not silent numbers
- 📁 **Folder tools**: one summary row per PDF, invoice totals per currency, flagged and unreadable files; or all line items as one flat table
- 🚦 **No silent empties**: every document has a `status` of `ok`, `NO_ROWS`, `NEEDS_REVIEW` or `MISMATCH`; documents with no line items are listed in `no_rows`, and documents whose embedded e-invoice XML disagrees with the printed page are listed in `mismatch`, so an agent never mistakes either for a clean extraction
- 👯 **Duplicate invoices** before they are paid twice: byte-identical files, the same seller + invoice number written differently (`INV-0042` vs `inv 42`, `ACME GmbH` vs `Acme`), and a softer hint for same seller + total + date. Totals per currency count each duplicate once
- 🔒 **Sandboxed and read-only**: only folders you pass on the command line are reachable (`..` and symlink escapes are refused), 25 MB and 200-file limits, nothing is written
- 🖥️ **CLI too**: `--scan` for a terminal summary, `--call TOOL` to see the exact JSON a tool returns
- 🪶 Parser: [invoice-pdf-extractor](https://github.com/purkat0301-sys/invoice-pdf-extractor) v0.6.0 (pinned to commit `232f0fd`, which includes later docs and CI pin work); pure Python, `pypdf`. MCP protocol implemented without an SDK

## Quick start

```bash
pip install git+https://github.com/purkat0301-sys/pdf-tables-mcp
pdf-tables-mcp ~/Invoices --scan
pdf-tables-mcp ~/Invoices        # run as an MCP server on stdio
```

MCP client config (Claude Desktop, Cursor, VS Code, ...), as in [examples/mcp.json](examples/mcp.json):

```json
{ "mcpServers": { "invoices": { "command": "pdf-tables-mcp", "args": ["/path/to/Invoices"] } } }
```

Then ask, for example: *"Which invoices in November don't add up, and what is the total per currency?"* or *"Did any supplier send the same invoice twice?"*

## How it works

```mermaid
flowchart LR
    A[AI agent] -->|tools/call| S[pdf-tables-mcp]
    S -->|path check| X{inside allowed folders?}
    X -- no --> E[error returned to agent]
    X -- yes --> P[invoice-pdf-extractor<br/>pypdf text layer]
    P --> C[parse fields, lines,<br/>transactions]
    C --> V[arithmetic checks]
    V --> S --> A
```

| Tool | Input | Returns |
|---|---|---|
| `list_pdfs` | `folder`, `recursive` | PDF files and sizes |
| `extract_pdf` | `path`, `doc_type`, `password` | full document with lines or transactions and `validation_issues` |
| `extract_folder` | `folder`, `recursive`, `doc_type` | summary rows with `status` and `amount_due`, `invoice_totals` per currency, `flagged` (`NEEDS_REVIEW`), `no_rows`, `mismatch` (embedded XML disagrees with the page), `duplicates`, `failed` (unreadable) |
| `find_duplicates` | `folder`, `recursive` | groups of `same_file`, `same_number` and `same_amount_date` (hint only) invoices |
| `invoice_lines` | `folder`, `recursive` | every invoice line item as one table |

What one document looks like (the PDF on the left, the tool result on the right):

<p>
<img src="docs/sample_invoice.png" alt="sample invoice PDF" width="380">
<img src="docs/extract.png" alt="extract_pdf JSON for the sample invoice" width="500">
</p>

## Compared with the inspiration

Built on my own [invoice-pdf-extractor](https://github.com/purkat0301-sys/invoice-pdf-extractor) after looking at general PDF-table MCP servers such as [wesseltl/pdf-mcp](https://github.com/wesseltl/pdf-mcp).

| | pdf-tables-mcp | wesseltl/pdf-mcp |
|---|---|---|
| Focus | invoices and bank statements | any table in PDF and Word documents |
| Named invoice / statement fields | ✅ | via configurable profiles (per its README) |
| Arithmetic checks (totals, VAT, balances) | ✅ built in | see project |
| Folder summary and totals per currency | ✅ | see project |
| Generic table extraction, Word files | ❌ | ✅ |
| Browser app, Excel export | ❌ (CLI + JSON) | ✅ |
| Scanned PDFs (OCR) | ❌ | ❌ (per its README) |
| Path sandbox | ✅ | see project |

If you need any table from any document, use pdf-mcp. If you need "read my invoices and show me the ones that are wrong", use this.

## FAQ

**Scanned invoices?** Not supported: they have no text layer. Run OCR first (for example `ocrmypdf in.pdf out.pdf`); the tool says so when it meets one.

**Which invoice layouts work?** Text-layer PDFs with labelled fields (Invoice No, Date, Subtotal, VAT, Total) and line items in rows. Run `--scan` on your own folder to see before connecting an agent.

**How sure is a duplicate?** `same_file` means identical bytes. `same_number` means the parser read the same seller and number from both PDFs, so check them before you act. `same_amount_date` is only a hint: a monthly fee with a new number each month can match. Only `same_file` and `same_number` copies are left out of the totals (the full sums are in `invoice_totals_with_duplicates`).

**Does anything leave my machine?** The server makes no network calls. What your MCP client sends to its model is up to the client.

## Limitations

- Layout-based parsing, reliable only on layouts similar to the parser's test samples. Unusual layouts can miss fields; the document is then marked `NEEDS_REVIEW`, `NO_ROWS` or `MISMATCH`. Parser benchmark (held-out set v4, clean headline: 77 of 95 fields, 81.1%, on 19 documents without the 4 self-labelled Spanish/Italian ones): see [invoice-pdf-extractor](https://github.com/purkat0301-sys/invoice-pdf-extractor#benchmark).
- Text-layer PDFs only; no OCR.
- Duplicate detection depends on the parser reading seller and number correctly; a missed field means no match for that check.
- Installs its parser from GitHub; not on PyPI yet.

## Roadmap

See [ROADMAP.md](ROADMAP.md): supplier, date-range and currency filters, CSV/XLSX export tool (opt-in folder).

## Related tools

By the same author: [invoice-pdf-extractor](https://github.com/purkat0301-sys/invoice-pdf-extractor) (the parser as a CLI) ·
[recon-kit](https://github.com/purkat0301-sys/recon-kit) (match invoices to payments) ·
[sheets-mcp](https://github.com/purkat0301-sys/sheets-mcp) (read-only SQL over CSV/XLSX) ·
[mcp-preflight](https://github.com/purkat0301-sys/mcp-preflight)

## Contributing

Issues and pull requests are welcome; a synthetic PDF that parses wrongly is the most useful bug report.
`pip install -e '.[dev]' && pytest`.

## License

[MIT](LICENSE)
