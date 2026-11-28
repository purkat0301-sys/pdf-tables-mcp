# Changelog

## 0.1.0 - 2026-11-29

### Added
- MCP stdio server with `list_pdfs`, `extract_pdf`, `extract_folder`, `invoice_lines`.
- Folder sandbox (no `..` or symlink escapes), size and file-count limits.
- `--scan` summary table and `--call` for single tool runs.
- Synthetic example invoices (one with a VAT mismatch) and statement; 11 tests including a stdio handshake.
