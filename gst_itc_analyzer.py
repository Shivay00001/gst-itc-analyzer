#!/usr/bin/env python3
"""GST ITC Eligibility & Mismatch Analyzer — 270 item #4.

Rules (CGST Act, 2017; verify on gst.gov.in / with a CA):
- Sec 16(1)/(2): ITC only on supplies used for business, with a
  tax invoice, goods/services received, tax paid to government, and
  the return furnished. Credit in GSTR-2B is the supplier-reported
  position; a purchase missing from GSTR-2B is flagged (credit
  should not be taken until it appears / is reconciled).
- Sec 16(4) (time bar): ITC for an invoice of an FY cannot be
  availed after 30 November of the following FY, or the date of
  furnishing the annual return for that FY, whichever is earlier.
  This engine applies the 30 November limb and labels it.
- Sec 17(5) blocked credits (user-selectable categories): motor
  vehicles (except when used for specified taxable supplies),
  food and beverages, outdoor catering, beauty treatment, health
  services, cosmetic/plastic surgery, membership of a club/health/
  fitness centre, life/health insurance, travel benefits to
  employees on vacation, works contract for immovable property,
  goods/services for personal use, goods lost/stolen/destroyed/
  written off, gifts/free samples, tax paid on non-business use.
- Invoice without a supplier GSTIN cannot support ITC (Sec 16(2)
  read with the invoice rules — a tax invoice must carry the
  supplier GSTIN).
- Mismatch: books taxable/tax vs GSTR-2B taxable/tax differing by
  more than Rs 0.50 is flagged (tolerance for rounding only).
"""
import datetime

GSTIN_RE = None  # compiled lazily below
import re as _re
GSTIN_RE = _re.compile(r"^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][1-9A-Z]Z[0-9A-Z]$")

BLOCKED_CATEGORIES = [
    "motor vehicle",
    "food and beverages / outdoor catering",
    "beauty treatment / health services / cosmetic surgery",
    "club / health / fitness centre membership",
    "life / health insurance",
    "travel benefits to employees (vacation)",
    "works contract — immovable property",
    "personal use",
    "goods lost / stolen / destroyed / written off",
    "gifts / free samples",
    "non-business use",
]
TOLERANCE = 0.50


def _num(v, field):
    try:
        n = float(v)
    except (TypeError, ValueError):
        raise ValueError("%s must be a number" % field)
    if n < 0:
        raise ValueError("%s cannot be negative" % field)
    return round(n, 2)


def _rows(payload, key):
    rows = payload.get(key) or []
    if not isinstance(rows, list):
        raise ValueError("%s must be a list" % key)
    out = []
    for i, r in enumerate(rows):
        if not isinstance(r, dict):
            raise ValueError("%s[%d] must be an object" % (key, i))
        inv = str(r.get("invoice", "") or "").strip()
        if not inv:
            raise ValueError("%s[%d].invoice is required" % (key, i))
        d = r.get("date")
        try:
            d = datetime.date.fromisoformat(str(d).strip())
        except (ValueError, AttributeError):
            raise ValueError("%s[%d].date must be YYYY-MM-DD" % (key, i))
        out.append({
            "gstin": str(r.get("gstin", "") or "").strip().upper(),
            "invoice": inv,
            "date": d,
            "taxable": _num(r.get("taxable", 0), "%s[%d].taxable" % (key, i)),
            "tax": _num(r.get("tax", 0), "%s[%d].tax" % (key, i)),
            "category": str(r.get("category", "") or "").strip().lower(),
        })
    return out


def parse_inputs(payload):
    if not isinstance(payload, dict):
        raise ValueError("payload must be an object")
    today = payload.get("today")
    if today:
        try:
            today = datetime.date.fromisoformat(str(today).strip())
        except ValueError:
            raise ValueError("today must be YYYY-MM-DD")
    else:
        today = datetime.date.today()
    blocked = payload.get("blocked_categories") or []
    if not isinstance(blocked, list):
        raise ValueError("blocked_categories must be a list")
    blocked = [str(b).strip().lower() for b in blocked]
    bad = [b for b in blocked if b not in BLOCKED_CATEGORIES]
    if bad:
        raise ValueError("unknown blocked category: %s" % bad[0])
    return {"books": _rows(payload, "books"),
            "gstr2b": _rows(payload, "gstr2b"),
            "blocked_categories": set(blocked), "today": today}


def _fy_end(d):
    # FY ends 31 March; invoice in FY starting 1 Apr of year Y ends 31 Mar Y+1
    return datetime.date(d.year + 1, 3, 31) if d.month >= 4 else datetime.date(d.year, 3, 31)


def _sec16_deadline(d):
    fy_end = _fy_end(d)
    return datetime.date(fy_end.year, 11, 30)


def build(inp):
    b2 = {}
    for r in inp["gstr2b"]:
        b2[(r["gstin"], r["invoice"])] = r
    rows = []
    eligible = ineligible = 0.0
    by_reason = {}
    for b in inp["books"]:
        flags = []
        match = b2.get((b["gstin"], b["invoice"]))
        if not b["gstin"]:
            flags.append("missing supplier GSTIN — ITC not supportable (Sec 16(2))")
        elif not GSTIN_RE.match(b["gstin"]):
            flags.append("supplier GSTIN format invalid")
        if match is None:
            flags.append("missing in GSTR-2B — do not claim until it appears")
        else:
            if abs(match["taxable"] - b["taxable"]) > TOLERANCE:
                flags.append("taxable mismatch: books Rs %.2f vs 2B Rs %.2f"
                             % (b["taxable"], match["taxable"]))
            if abs(match["tax"] - b["tax"]) > TOLERANCE:
                flags.append("tax mismatch: books Rs %.2f vs 2B Rs %.2f"
                             % (b["tax"], match["tax"]))
        if b["category"] in inp["blocked_categories"]:
            flags.append("blocked credit u/s 17(5): %s" % b["category"])
        deadline = _sec16_deadline(b["date"])
        if inp["today"] > deadline:
            flags.append("time-barred u/s 16(4): ITC deadline was %s"
                         % deadline.isoformat())
        ok = not flags
        if ok:
            eligible += b["tax"]
        else:
            ineligible += b["tax"]
            for f in flags:
                key = f.split(" — ")[0].split(":")[0]
                by_reason[key] = by_reason.get(key, 0.0) + b["tax"]
        rows.append({**{k: (v.isoformat() if isinstance(v, datetime.date) else v)
                        for k, v in b.items()},
                     "flags": flags, "eligible": ok,
                     "sec16_deadline": deadline.isoformat(),
                     "in_2b": match is not None})
    return {
        "title": "GST ITC eligibility & mismatch analysis",
        "today": inp["today"].isoformat(),
        "rows": rows,
        "eligible_itc": round(eligible, 2),
        "ineligible_itc": round(ineligible, 2),
        "total_itc_claimed": round(eligible + ineligible, 2),
        "ineligible_by_reason": {k: round(v, 2) for k, v in by_reason.items()},
        "books_count": len(inp["books"]),
        "matched_count": sum(1 for r in rows if r["in_2b"]),
        "rules": [
            "Sec 16(2): ITC needs a tax invoice, receipt of goods/services, "
            "tax paid to government, return furnished.",
            "Sec 16(4): ITC time-barred after 30 Nov of the FY following "
            "the invoice FY (or annual-return date, whichever earlier).",
            "Sec 17(5): blocked credits — motor vehicles, food/beverages, "
            "personal use, gifts, works contract for immovable property, etc.",
            "A purchase missing from GSTR-2B should not be claimed until "
            "it appears / is reconciled with the supplier.",
        ],
    }


def export_text(result, fmt):
    lines = []
    if fmt == "md":
        lines.append("# " + result["title"])
        lines.append("")
        lines.append("**Today:** %s | **Books rows:** %d | **Matched in 2B:** %d"
                     % (result["today"], result["books_count"], result["matched_count"]))
        lines.append("Eligible ITC: Rs %.2f | Ineligible ITC: Rs %.2f | Total claimed: Rs %.2f"
                     % (result["eligible_itc"], result["ineligible_itc"], result["total_itc_claimed"]))
        lines.append("")
        for r in result["rows"]:
            lines.append("- %s %s — tax Rs %.2f — %s"
                         % (r["gstin"] or "(no GSTIN)", r["invoice"], r["tax"],
                            "ELIGIBLE" if r["eligible"] else "; ".join(r["flags"])))
        lines.append("")
        for r in result["rules"]:
            lines.append("- " + r)
    else:
        lines.append(result["title"])
        lines.append("Eligible ITC: Rs %.2f" % result["eligible_itc"])
        lines.append("Ineligible ITC: Rs %.2f" % result["ineligible_itc"])
        for r in result["rows"]:
            lines.append("- %s %s Rs %.2f %s"
                         % (r["gstin"] or "(no GSTIN)", r["invoice"], r["tax"],
                            "ELIGIBLE" if r["eligible"] else "; ".join(r["flags"])))
    return "\n".join(lines) + "\n"
