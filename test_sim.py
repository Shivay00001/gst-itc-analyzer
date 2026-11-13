#!/usr/bin/env python3
"""Sim tests for gst-itc-analyzer (no server, no LLM).

Run: python3 test_sim.py
"""
import sys

import gst_itc_analyzer as E

PASSED = 0
FAILED = []


def check(name, cond, extra=""):
    global PASSED
    if cond:
        PASSED += 1
    else:
        FAILED.append("%s %s" % (name, extra))


def base(**kw):
    p = {"today": "2026-11-13", "blocked_categories": ["motor vehicle"],
         "books": [], "gstr2b": []}
    p.update(kw)
    return p


def row(gstin="27ABCDE1234F1Z5", inv="INV-1", date="2026-04-15",
        taxable=100000, tax=18000, category=""):
    return {"gstin": gstin, "invoice": inv, "date": date,
            "taxable": taxable, "tax": tax, "category": category}


def main():
    # (a) exact match -> eligible
    r = E.build(E.parse_inputs(base(books=[row()], gstr2b=[row()])))
    check("a: eligible 18000", r["eligible_itc"] == 18000.0, str(r["eligible_itc"]))
    check("a: ineligible 0", r["ineligible_itc"] == 0.0)
    check("a: matched 1", r["matched_count"] == 1)
    # (b) missing in 2B -> ineligible, flagged
    r = E.build(E.parse_inputs(base(books=[row()], gstr2b=[])))
    check("b: ineligible 18000", r["ineligible_itc"] == 18000.0)
    check("b: flag missing in 2B", any("missing in GSTR-2B" in f for f in r["rows"][0]["flags"]),
          str(r["rows"][0]["flags"]))
    # (c) tax mismatch (books 18000 vs 2B 17000) -> flagged, ineligible
    r = E.build(E.parse_inputs(base(books=[row()],
        gstr2b=[row(tax=17000)])))
    check("c: tax mismatch flagged", any("tax mismatch" in f for f in r["rows"][0]["flags"]),
          str(r["rows"][0]["flags"]))
    # (d) taxable mismatch
    r = E.build(E.parse_inputs(base(books=[row()],
        gstr2b=[row(taxable=90000, tax=16200)])))
    check("d: taxable mismatch flagged", any("taxable mismatch" in f for f in r["rows"][0]["flags"]),
          str(r["rows"][0]["flags"]))
    # (e) rounding tolerance: 0.40 difference is NOT a mismatch
    r = E.build(E.parse_inputs(base(books=[row(tax=18000)],
        gstr2b=[row(tax=18000.4)])))
    check("e: 0.40 diff tolerated", r["rows"][0]["eligible"] is True,
          str(r["rows"][0]["flags"]))
    # (f) blocked 17(5): motor vehicle category, in 2B, still ineligible
    r = E.build(E.parse_inputs(base(
        books=[row(inv="INV-2", category="motor vehicle")],
        gstr2b=[row(inv="INV-2", category="motor vehicle")])))
    check("f: blocked ineligible", r["ineligible_itc"] == 18000.0)
    check("f: 17(5) flag", any("17(5)" in f for f in r["rows"][0]["flags"]),
          str(r["rows"][0]["flags"]))
    # (g) same category but NOT selected as blocked -> eligible
    r = E.build(E.parse_inputs(base(blocked_categories=[],
        books=[row(inv="INV-2", category="motor vehicle")],
        gstr2b=[row(inv="INV-2", category="motor vehicle")])))
    check("g: unselected category eligible", r["eligible_itc"] == 18000.0)
    # (h) time-barred Sec 16(4): invoice Apr 2025 (FY 2025-26) ->
    # deadline 30 Nov 2026; today 2026-12-15 -> barred
    r = E.build(E.parse_inputs(base(today="2026-12-15",
        books=[row(date="2025-04-15")], gstr2b=[row(date="2025-04-15")])))
    check("h: time-barred flagged", any("16(4)" in f for f in r["rows"][0]["flags"]),
          str(r["rows"][0]["flags"]))
    check("h: deadline 2026-11-30", r["rows"][0]["sec16_deadline"] == "2026-11-30",
          r["rows"][0]["sec16_deadline"])
    # (i) not time-barred: invoice Apr 2026, today Nov 2026
    r = E.build(E.parse_inputs(base(books=[row()], gstr2b=[row()])))
    check("i: Apr 2026 not barred", r["rows"][0]["eligible"] is True,
          str(r["rows"][0]["flags"]))
    # (j) invoice without GSTIN -> ineligible
    r = E.build(E.parse_inputs(base(books=[row(gstin="")], gstr2b=[])))
    check("j: no GSTIN flagged", any("GSTIN" in f for f in r["rows"][0]["flags"]),
          str(r["rows"][0]["flags"]))
    check("j: no GSTIN ineligible", r["ineligible_itc"] == 18000.0)
    # (k) invalid GSTIN format flagged
    r = E.build(E.parse_inputs(base(books=[row(gstin="BAD")], gstr2b=[])))
    check("k: bad GSTIN flagged", any("format invalid" in f for f in r["rows"][0]["flags"]),
          str(r["rows"][0]["flags"]))
    # (l) mixed totals
    r = E.build(E.parse_inputs(base(
        books=[row(inv="A"), row(inv="B"), row(inv="C", category="motor vehicle")],
        gstr2b=[row(inv="A"), row(inv="B"), row(inv="C", category="motor vehicle")])))
    check("l: eligible 36000", r["eligible_itc"] == 36000.0, str(r["eligible_itc"]))
    check("l: ineligible 18000", r["ineligible_itc"] == 18000.0)
    # (m) validation
    for bad, why in [
            (base(blocked_categories=["rocket fuel"]), "unknown blocked category"),
            (base(books=[{"gstin": "27ABCDE1234F1Z5", "date": "2026-04-15",
                          "taxable": 1, "tax": 1}]), "missing invoice"),
            (base(books=[row(date="15-04-2026")]), "bad date"),
            ("not a dict", "non-dict payload"),
    ]:
        try:
            E.parse_inputs(bad)
            check("reject: " + why, False, "no ValueError")
        except ValueError:
            check("reject: " + why, True)
    md = E.export_text(r, "md")
    check("export md has Eligible ITC", "Eligible ITC" in md)
    check("export mentions Sec 16(4)", "16(4)" in md)

    print("%d passed, %d failed" % (PASSED, len(FAILED)))
    for f in FAILED:
        print("FAIL:", f)
    return 1 if FAILED else 0


if __name__ == "__main__":
    sys.exit(main())
