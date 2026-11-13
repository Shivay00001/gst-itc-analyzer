# brain.md — GST ITC Eligibility & Mismatch Analyzer

## Requirements
Books purchase rows + GSTR-2B rows (supplier GSTIN, invoice no, date, taxable, tax) -> flags: missing in 2B, value/tax mismatch, blocked credits u/s 17(5) (user-selectable categories), time-barred (Sec 16(4): 30 Nov of next FY), invoice without GSTIN. Shows eligible vs ineligible ITC totals.

## Architecture
- `app.py` — stdlib-only HTTP server (calc/save/list/open/export/delete/status) + security headers.
- `<engine>.py` — pure rule engine: `parse_inputs(payload)` + `build(inp)` + `export_text(result, fmt)`. No I/O, no network.
- `index.html` — fully standalone: the same rules re-implemented in client JS, localStorage persistence, CSV/JSON export, no CDN.
- `storage.py` — local JSON store (`data/items.json`, capped at 100).
- `test_sim.py` — engine rule tests. `test_live.py` — real HTTP server tests.

## Current state
Built 13 Nov 2026 (Wave 1, Batch A). Sim + live tests green (see README/test output). Private GitHub repo + Cloudflare Pages deploy — see final build report for URLs.

## Important decisions
- Stdlib only, ₹0, no PHP, no R2, no external deps.
- Rules cited in-app (section numbers); uncertain rules labelled, never invented.
- Design generations: see README "Design generations" (Main Researcher System method).
