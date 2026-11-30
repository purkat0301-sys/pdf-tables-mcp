# Changelog

## 0.4.0 - 2026-11-30

### Added
- Duplicate-invoice detection: new `find_duplicates` tool and a `duplicates` list in `extract_folder`. Three kinds: `same_file` (identical SHA-256), `same_number` (same seller and invoice number, ignoring case, punctuation, legal-form suffixes such as GmbH/Ltd/LLP and zero padding) and `same_amount_date` (same seller, total, currency and date with a different number; a hint only).
- `invoice_totals` now count each `same_file` / `same_number` duplicate once; when any were left out, `invoice_totals_with_duplicates` has the full sums.
- `--scan` prints a `duplicates: N` count and one line per group, and exits 1 when duplicates are found.
- 8 tests (22 total), including generated PDFs with a re-sent invoice and a copied file.

## 0.3.0 - 2026-11-29

### Added
- Status `MISMATCH` (embedded e-invoice XML disagrees with the printed page) as its own class: a note on the document, a separate `mismatch` list in `extract_folder`, and a distinct `--scan` label. `NEEDS_REVIEW` is now labelled as such in `--scan` (it was previously shown as `MISMATCH`).
- `amount_due` in document summaries when it differs from the invoice total.

### Changed
- invoice-pdf-extractor dependency pinned to v0.6.0 plus later docs/CI (commit 232f0fd, which includes the pin-dependencies merge). New statuses and `amount_due` come from that release.
- CI: GitHub Actions are pinned to commit SHAs, git installs in CI and git dependencies are pinned to commit SHAs, and third-party Python packages are installed with `constraints-ci.txt` (exact versions, regenerated with `uv pip compile`).

## 0.2.0 - 2026-11-29

### Added
- `status` on every document (`ok`, `NO_ROWS`, `NEEDS_REVIEW`) and a separate `no_rows` list in `extract_folder`, so an empty extraction is never reported as clean. `--scan` shows `NO ROWS` and exits 1.

### Changed
- invoice-pdf-extractor dependency pinned to v0.2.0 (commit eef2515): real-layout parsing, multilingual labels, fixed invoice vs bank-statement classification.

## 0.1.0 - 2026-11-29

### Added
- MCP stdio server with `list_pdfs`, `extract_pdf`, `extract_folder`, `invoice_lines`.
- Folder sandbox (no `..` or symlink escapes), size and file-count limits.
- `--scan` summary table and `--call` for single tool runs.
- Synthetic example invoices (one with a VAT mismatch) and statement; 11 tests including a stdio handshake.
