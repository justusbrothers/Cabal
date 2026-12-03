# Nightwatch — Plan

Nightwatch is a Cabal app that analyzes comic book order data from **Lunar** and **Penguin**
CSV exports. It answers: what are we ordering week over week, what does any given week
look like, which creators are trending, and where do the two distributors' orders overlap.

- All pages live under `/nightwatch/`
- Follows the **Nexus pattern** (server-side pandas + Django templates) — not Cerebro's client-side IndexedDB
- Naming follows the villain theme (Nexus, Cerebro, Oracle, Nightwatch…)

## Source Data

`data/` (repo root, git-ignored — cost/price columns are sensitive) is the source of truth.
Raw CSVs are never modified; the DB is the analyzed view.

Current samples: `lunar-1202.csv`, `lunar-1209.csv`, `penguin-1125.csv`, `penguin-1202.csv`.

### Lunar schema (header on row 5)

| Column | Notes |
|---|---|
| Code | e.g. `0726MP1054` |
| Title | |
| Qty | |
| Retail | list price |
| Discount | percent |
| Discounted Price | unit cost to us |
| Total | Qty × Discounted Price |
| UPC | 13-digit EAN |
| PO Number | e.g. `reg0817` — normalize (see below) |
| In-Store Date | week date |
| Item Category | `1` |
| Country of Origin | |

- **Margin** = Retail − Discounted Price
- **PO type normalization**: `reg 11/11`, `Reg 10-26` → `reg`; `sub 11-2` → `sub`;
  `Rfoc 11-2`, `foc-08-24`, `FOC 9/28` → `foc`; `sale books` → `sale-books`
- **$0 promo rows** exist (e.g. LEGION TATTOO BUNDLE PROMO in lunar-1209) — parse layer must
  handle zero-price lines, not crash or drop them
- **Within-file dedup**: Lunar reg+sub rows for the same SKU aggregate into one line
  (qty summed, order type noted)

### Penguin schema (header on row 10)

| Column | Notes |
|---|---|
| Carton # | |
| Title | cover labels inconsistent: `CVR A` vs `Cover A` — normalize |
| Author | "Penguin Author" column; comma-joined list, creator trends key off first entry |
| ISBN | 13-digit EAN |
| Format | `Comic Book`, etc. |
| On Sale | week date |
| Carton Qty | carton *capacity* — not an order qty |
| Quantity | actual order qty |

- Header block above the table: `Delivery Number`, `Shipped on`, `Total Quantity`,
  `Ship-to Account#`, `Sales Order#`, `Invoice(s)#` (comma-joined multi-invoice possible)
- **No pricing columns** — cost/margin views are Lunar-only

### Cross-distributor join key

13-digit EAN **prefix** (publisher code) + 4-digit **variant suffix**:
`810196` = DC, `759606` = Marvel, `761568` = Dark Horse, `649856` = Image.
The last digits differ per distributor even for the same title/cover — hence join on
prefix + suffix, not full EAN.

### Parsing constraints

- Each file needs a **proper header-row finder** (Lunar row 5, Penguin row 10, but don't
  hardcode — detect the header row).
- **Do NOT reuse `nexus/csv.py`'s `is_penguin` sniffer** (lines 88–91) — it's broken.

## Database — raw SQL on the default connection (Avisia pattern, locked decision)

Mirror **Avisia exactly** (`cabal/apps/avisia/core.py`): no Django models, no
migrations, no router, no separate database, no InvenTree settings changes.
Raw SQL on Django's **default connection** (Postgres in production — Avisia's
Postgres-specific `ON CONFLICT` SQL proves the engine).

- Module-level `_tables_ensured` flag + `threading.Lock` double-checked guard; the
  flag is set only after the DDL succeeds, so a failed first run retries on the
  next request
- `_ensure_db_tables()` runs `CREATE TABLE IF NOT EXISTS ...` once per process
- Wipe is a plain `DELETE FROM ...;`
- Reads are `cursor.fetchall()` mapped to dicts
- `logger = logging.getLogger("Nightwatch")`

**Tables** (lowercase snake_case throughout):

- `nightwatch_weeks` — id (serial PK), distributor, week_date (DATE), source_file,
  imported_at (TIMESTAMPTZ), line_count, content_hash (SHA-256, for change
  warnings on re-import); UNIQUE (distributor, week_date)
- `nightwatch_order_lines` — id (serial PK), distributor, week_date (DATE), title,
  creator, ean, publisher, pub_prefix (6-digit EAN prefix), variant_suffix (4-digit),
  format, qty, retail, discount, discounted_price, total, margin (Lunar, null for
  Penguin), po_type, po_types (populated when dedup merged multiple types),
  dedup_note

**Idempotent import**: key `(distributor, week_date)`; re-import deletes that
week's lines and re-inserts them in one transaction; warn if content changed
(content hash mismatch).

**Cross-distributor overlap**: computed at query time from `nightwatch_order_lines`
on the pub_prefix + variant_suffix join key (no separate table).

**DB is populated only on upload** — nothing pre-seeded. End of build: seed with the 4 samples.

## Import Page (first-class page at `/nightwatch/import/`)

- GET: multi-file CSV upload form
- POST: runs the full dedup pipeline, then shows a **per-file import report**
  (file → week detected, lines in, lines after dedup, created/replaced, warnings)
- Below: **week management list** — each imported week with per-week delete, plus a
  **purge-all** button
- Auth: anonymous-redirect like the Avisia views (`staff_member_required` /
  `login_required`)

## Build Order

1. `core.py` — DB layer (Avisia-style `_ensure_db_tables` + raw DDL on the default
   connection) + import pipeline (parse → dedup → replace week in a transaction)
2. `parsers.py` — header finder, Lunar/Penguin parsers, PO normalization,
   within-file dedup, overlap join key
3. Tests (parsing edge cases: $0 promos, PO variants, cover-label normalization,
   dedup aggregation, header detection, re-import replace)
4. Import page (form + report + week management)
5. Hub page — overview of all weeks
6. Lunar dashboard — per-week snapshot + week-over-week deltas, margins, creator trends
7. Penguin dashboard — per-week snapshot + week-over-week deltas, creator trends
8. Cross-distributor overlap panel
9. URLs (`cabal/urls.py`) + portal card in `cabal.html`
10. Seed with the 4 sample CSVs

## URLs (planned)

- `/nightwatch/` — hub
- `/nightwatch/import/` — import + week management (GET/POST)
- `/nightwatch/week/<int:pk>/` — single-week snapshot (either distributor)
- `/nightwatch/lunar/` — Lunar dashboard (trends, deltas, creators)
- `/nightwatch/penguin/` — Penguin dashboard (trends, deltas, creators)
- `/nightwatch/overlap/` — cross-distributor overlap

## Out of Scope / Blocked

- **Real time-series/forecasting** — only 2 weeks per distributor currently; needs more CSVs
- **Sell-through** — no POS data
- **Penguin cost/margin** — no pricing columns in Penguin exports

## File Layout (target)

```
cabal/apps/nightwatch/
    PLAN.md            <- this file
    __init__.py        <- re-exports (mirrors avisia/__init__.py)
    core.py            <- DB layer + import pipeline + analysis queries
    parsers.py         <- header finder, Lunar/Penguin parsers, dedup, join key
    views.py           <- hub, dashboards, overlap, import
cabal/templates/nightwatch/
    nightwatch.html    <- hub
    import.html
    week.html
    lunar.html
    penguin.html
    overlap.html
```

Registration touchpoints: `cabal/apps/__init__.py`, `cabal/urls.py`,
`cabal/templates/cabal/cabal.html` (portal card).
