"""pdf-tables-mcp command line."""
from __future__ import annotations

import argparse
import json
import sys

from . import __version__
from .mcp import ToolError
from .tools import Sandbox, build


def scan_table(res: dict) -> str:
    head = ["file", "type", "number", "date", "cur", "total", "check"]
    rows = []
    for d in res["documents"]:
        total = d.get("total", d.get("closing_balance"))
        status = d.get("status")
        if d["validation_ok"]:
            check = "ok"
        elif status == "NO_ROWS":
            check = "NO ROWS: no line items found"
        elif status == "MISMATCH":
            check = "MISMATCH: " + "; ".join(d["issues"])
        else:
            check = "NEEDS_REVIEW: " + "; ".join(d["issues"])
        rows.append([d["file"], d["doc_type"], d.get("invoice_no", d.get("account_holder", "")),
                     d.get("invoice_date", ""), d.get("currency", ""),
                     "" if total is None else f"{total:,.2f}", check])
    for f in res["failed"]:
        rows.append([f["file"], "-", "", "", "", "", "ERROR: " + f["error"]])
    w = [max(len(h), *(len(r[i]) for r in rows)) if rows else len(h) for i, h in enumerate(head)]
    line = lambda c: "  ".join(v.rjust(w[i]) if i == 5 else v.ljust(w[i]) for i, v in enumerate(c)).rstrip()
    out = [line(head), line(["-" * x for x in w])] + [line(r) for r in rows]
    totals = ", ".join(f"{k} {v:,.2f}" for k, v in res["invoice_totals"].items()) or "none"
    dups = res.get("duplicates") or []
    out.append(f"\n{res['count']} PDFs; invoice totals: {totals}; flagged: {len(res['flagged'])}; no rows: {len(res['no_rows'])}; mismatch: {len(res.get('mismatch') or [])}; duplicates: {len(dups)}; unreadable: {len(res['failed'])}")
    labels = {"same_file": "DUPLICATE (identical file)", "same_number": "DUPLICATE (same seller + number)",
              "same_amount_date": "POSSIBLE DUPLICATE (same seller + total + date)"}
    for g in dups:
        out.append(f"{labels[g['kind']]}: {', '.join(g['files'])}")
    if res.get("invoice_totals_with_duplicates"):
        raw = ", ".join(f"{k} {v:,.2f}" for k, v in res["invoice_totals_with_duplicates"].items())
        out.append(f"(totals count each duplicate once; with every copy: {raw})")
    return "\n".join(out)


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="pdf-tables-mcp",
                                description="MCP server that turns invoice and bank-statement PDFs into structured data.")
    p.add_argument("--version", action="version", version=f"pdf-tables-mcp {__version__}")
    p.add_argument("roots", nargs="*", help="allowed folders (default: current folder)")
    p.add_argument("--call", metavar="TOOL", help="run one tool and print its JSON instead of serving")
    p.add_argument("--args", default="{}", help="JSON arguments for --call")
    p.add_argument("--scan", action="store_true", help="print a summary table of the PDFs in the first folder and exit")
    a = p.parse_args(argv)
    sb = Sandbox(a.roots)
    for r in sb.roots:
        if not r.is_dir():
            print(f"error: not a folder: {r}", file=sys.stderr)
            return 2
    srv = build(sb)
    if a.scan:
        res = srv.tools["extract_folder"][1]()
        print(scan_table(res))
        return 1 if res["flagged"] or res["no_rows"] or res["failed"] or res.get("mismatch") or res.get("duplicates") else 0
    if a.call:
        if a.call not in srv.tools:
            print(f"error: unknown tool {a.call}; tools: {', '.join(srv.tools)}", file=sys.stderr)
            return 2
        try:
            res = srv.tools[a.call][1](**json.loads(a.args))
        except (ToolError, TypeError, ValueError) as e:
            print(f"error: {e}", file=sys.stderr)
            return 1
        print(json.dumps(res, indent=1, ensure_ascii=False))
        return 0
    print(f"pdf-tables-mcp {__version__}: serving {', '.join(map(str, sb.roots))}", file=sys.stderr)
    srv.run()
    return 0


if __name__ == "__main__":
    sys.exit(main())
