"""Duplicate-invoice detection across a folder of extracted documents.

Three kinds, strongest first:

- ``same_file``: byte-identical PDFs (SHA-256), e.g. the same attachment saved twice.
- ``same_number``: same seller and same invoice number after normalization
  (case, spaces, punctuation, legal-form suffixes and leading zeros ignored).
- ``same_amount_date``: same seller, total, currency and invoice date but a
  different number. Only a hint: recurring monthly fees can look like this.

A document is reported in at most one group per kind. Only invoices are
compared; bank statements are ignored.
"""
from __future__ import annotations

import re
import unicodedata
from collections import defaultdict

LEGAL_FORMS = {
    "gmbh", "ag", "kg", "ug", "ltd", "limited", "llc", "llp", "inc", "incorporated", "corp", "corporation",
    "co", "company", "plc", "sa", "sas", "sarl", "srl", "spa", "bv", "nv", "oy", "ab", "as", "aps",
    "too", "ooo", "ip", "kft", "sro", "sp", "zoo", "pty", "pte", "kk",
}


def norm_seller(name: str | None) -> str:
    if not name:
        return ""
    s = unicodedata.normalize("NFKC", name).casefold()
    words = re.findall(r"\w+", s)
    while words and words[-1] in LEGAL_FORMS:
        words.pop()
    return " ".join(words)


def norm_number(number: str | None) -> str:
    if not number:
        return ""
    tokens = re.split(r"[\W_]+", unicodedata.normalize("NFKC", str(number)).upper())
    # "INV-0042" and "INV42" are the same number: strip zeros that pad each digit run
    return "".join(re.sub(r"(?<!\d)0+(?=\d)", "", t) for t in tokens)


def find_duplicates(docs: list[dict]) -> list[dict]:
    """`docs` are folder summary rows with `file`, `doc_type`, `seller`,
    `invoice_no`, `invoice_date`, `currency`, `total` and optional `sha256`.

    Returns groups: ``{"kind", "files", "key"}`` sorted by kind then file.
    """
    invoices = [d for d in docs if d.get("doc_type") == "invoice"]
    groups: list[dict] = []

    def collect(kind: str, keyfn, describe):
        buckets: dict[tuple, list[dict]] = defaultdict(list)
        for d in invoices:
            key = keyfn(d)
            if key is not None:
                buckets[key].append(d)
        for key, members in buckets.items():
            if len(members) > 1:
                groups.append({"kind": kind, "files": sorted(m["file"] for m in members), "key": describe(members[0])})

    collect("same_file", lambda d: (d["sha256"],) if d.get("sha256") else None,
            lambda d: {"sha256": d["sha256"]})

    same_file = {f for g in groups for f in g["files"][1:]}  # keep the first copy for the other checks

    def number_key(d):
        if d["file"] in same_file:
            return None
        s, n = norm_seller(d.get("seller")), norm_number(d.get("invoice_no"))
        return (s, n) if s and n else None

    collect("same_number", number_key,
            lambda d: {"seller": d.get("seller"), "invoice_no": d.get("invoice_no")})

    def amount_key(d):
        if d["file"] in same_file or d.get("total") is None or not d.get("invoice_date"):
            return None
        s = norm_seller(d.get("seller"))
        return (s, round(float(d["total"]), 2), (d.get("currency") or "").upper(), d["invoice_date"]) if s else None

    before = len(groups)
    collect("same_amount_date", amount_key,
            lambda d: {"seller": d.get("seller"), "total": d.get("total"), "currency": d.get("currency"),
                       "invoice_date": d.get("invoice_date")})
    # drop amount/date groups that are fully explained by a same_number group
    numbered = [set(g["files"]) for g in groups[:before] if g["kind"] == "same_number"]
    groups[before:] = [g for g in groups[before:]
                       if not any(set(g["files"]) <= s for s in numbered)]

    order = {"same_file": 0, "same_number": 1, "same_amount_date": 2}
    return sorted(groups, key=lambda g: (order[g["kind"]], g["files"]))


def extra_copies(groups: list[dict]) -> set[str]:
    """Files to leave out of totals: every copy after the first in same_file and
    same_number groups (same_amount_date is only a hint and is not removed)."""
    out: set[str] = set()
    for g in groups:
        if g["kind"] in ("same_file", "same_number"):
            out.update(g["files"][1:])
    return out
