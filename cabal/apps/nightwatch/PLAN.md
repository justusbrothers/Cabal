# Nightwatch — Plan (v2, resume-ready)

Nightwatch is a Cabal app that ingests **all** business data — Lunar & Penguin
distributor exports (orders **and** deliveries) plus **Whatnot earnings CSVs** —
into Postgres, and builds analysis tools on top. The first tool is
**Popular Series**: ordered vs. sold per series, to stop over-ordering slow books.

- All pages live under `/nightwatch/`
- Follows the **Avisia pattern** (locked): raw SQL on the default Postgres
  connection, no Django models, no migrations, no routers
- Server-side processing + Django templates; `staff_member_required` views
- `data/` (repo root, git-ignored — prices are sensitive) is the source of
  truth. Raw CSVs are never modified; the DB is the analyzed view.
- Naming follows the villain theme (Nexus, Cerebro, Oracle, Nightwatch…)

## Status

- **v1 (SHIPPED):** import + dashboards for Lunar/Penguin *delivery* files only.
  All 6 pages work, 5 delivery files imported. See git log.
- **v2 (APPROVED, NOT STARTED):** order files, Whatnot sales, Popular Series.
  Build order below. Nothing in v2 is implemented yet.

## Source Data (all 9 files verified, Dec 2026)

Naming: `{distributor}-{MMDD}-{order|delivery}.csv`;
Whatnot: `{mon}_{dd}__{dd}_{year}_earnings.csv` (double underscore).

### Lunar — delivery (4 files: `lunar-1118-delivery`, `lunar-1125-delivery`,
`lunar-1202-delivery`, `lunar-1209-delivery`)

- Preamble lines, then **12-col header** (old code finds it via
  `find_header_row()`): `Code,Title,Qty,Retail,Discount,Discounted Price,Total,UPC,PO Number,In-Store Date,Item Category,Country of Origin`
- Week date comes from **In-Store Date**.
- `PO Number` like `reg0817` — normalize to type (`reg`/`sub`/`foc`/`sale-books`).
- `$0 promo rows` exist — handle, don't drop.
- Reg+sub rows for the same SKU duplicate per PO type → `_dedup_lunar()` merges.

### Lunar — order (1 file: `lunar-1209-order`)

- **Clean header on line 1**, 8 cols: `Code,Title,Qty,Retail,Discount,Discounted Price,Total,UPC`
- **No PO Number, no In-Store Date** → week must come from **filename MMDD**
  (1209 → 2026-12-09). `parse_lunar()` currently defaults to `date.today()` —
  override with filename-derived week.
- Already one row per UPC — no dedup needed.

### Penguin — delivery (2 files: `penguin-1125-delivery`, `penguin-1202-delivery`)

- **UTF-8 BOM on line 1**; header on **line 10**:
  `Carton #,Estimated Delivery Date,Shipper,Tracking Number,Title,Author,ISBN,Format,On Sale,Carton Qty,Quantity`
- **No pricing columns** — cost/margin views are Lunar-only.
- `Carton Qty` is carton *capacity*, not order qty.

### Penguin — order (1 file: `penguin-1209-order`)

- **UTF-8 BOM on line 1**; preamble lines 2–14 (includes
  `Total Due,$123.68`, `Order Create Date 2026-12-01`); **header on line 15**:
  `Line,Description,ISBN,Warehouse,Price,Discount %,Net Value,Qty,Net Amount,Order Status`
- **Title = `Description`**; qty = `Qty`; pricing in `Price`, `Discount %`,
  `Net Value`, `Net Amount`; `Order Status` observed: all `Backordered` —
  keep for audit, never merge into delivered.
- **Description values contain quoted commas** → must parse with the `csv`
  module (quote-aware), not naive split.
- No In-Store/On-Sale date in order file → week from **filename MMDD**.

### Whatnot earnings (1 file: `nov_23__29_2026_earnings.csv`)

- 222 data rows, all `TRANSACTION_TYPE=ORDER_EARNINGS`; **all 222 `ORDER_ID`s
  distinct** (verified → `UNIQUE (week_date, order_id)` upsert is safe).
- 34-col header; week from `REPORT_START_DATE` (e.g. `2026-11-23 00:00:00`).
- Money cols: `BUYER_PAID`, `TRANSACTION_AMOUNT`, `COMMISSION_FEE`,
  `PAYMENT_PROCESSING_FEE`, `SHIPPING_FEE`, `COST_OF_GOODS`.
- `BUY_FORMAT`: AUCTION 158 / GIVEAWAY 51 / BUY_IT_NOW 13.
- **GIVEAWAY rows: empty SKU and COGS, all money `0.00`** — count units,
  treat as $0 revenue, exclude from revenue calculations.
- 126 SKUs shaped like `CB_{PUB}_{SERIES}-{ISSUE}{COVER?}` — decodable;
  the SERIES part is the join to distributor series names.

## Schema — current (v1, live)

- `nightwatch_weeks` — id, distributor, week_date (DATE), source_file,
  imported_at, line_count, content_hash; **UNIQUE (distributor, week_date)**
- `nightwatch_order_lines` — id, distributor, week_date, title, creator, ean,
  publisher, pub_prefix (6), variant_suffix (4), format, qty, retail, discount,
  discounted_price, total, margin (Lunar-only), po_type, po_types, dedup_note

Cross-distributor join key = EAN pub_prefix + variant_suffix (last digits
differ per distributor even for the same cover). `get_join_key()` in parsers.py.

## v2 schema changes (locked decisions)

1. **`record_type` column** (`order` | `delivery`) on `nightwatch_weeks`.
   Swap constraint → **UNIQUE (distributor, record_type, week_date)**.
   `_ensure_db_tables()` uses `CREATE ... IF NOT EXISTS`, so the swap needs an
   **explicit `ALTER TABLE ... DROP CONSTRAINT` + `ADD CONSTRAINT`** on existing DBs.
   `import_week()`'s `ON CONFLICT` target must be updated to match.
   `get_week_lines()` must accept/filter `record_type` (default: delivery, to
   preserve v1 dashboards).
2. **`nightwatch_sales`** — Whatnot rows. Upkey **UNIQUE (week_date, order_id)**.
   Money cols nullable; tolerate empty strings (GIVEAWAY).
3. **`nightwatch_series_map`** — series-name matches:
   (whatnot_sku or series, distributor, series_name, source `auto`|`manual`).
   **Manual matches persist and win** over auto-fuzzy on re-import.
4. **Fuzzy matching**: `difflib.SequenceMatcher`, score ≥ ~0.8 auto-creates a
   match; below threshold → series shown in UI with **top-3 candidates +
   one-click manual link** (`link_series()` in core.py).
5. **Popular Series metric**:
   - **Sell-through = sold ÷ delivered** (ordered tracked as a separate column;
     backorders kept for audit, never count as delivered)
   - **Over-order flag: ordered ≥ 2× delivered AND sell-through < 25%**
   - Lunar `Code` (e.g. `1026DC8315`) also encodes pub+series+issue —
     secondary decodable source if needed.

## v2 Build Order (approved, do in this sequence)

1. **`parsers.py`**
   - Whatnot parser + SKU decoder (series out of `CB_{PUB}_{SERIES}-...`)
   - `parse_csv_file()`: detect Whatnot **before** `find_header_row()` can
     raise — branch on `_earnings.csv` filename / header `ORDER_ID`+`TRANSACTION_TYPE`
   - Lunar **order branch**: week from filename MMDD (pass explicit
     `week_date` into `parse_lunar()`; don't rely on In-Store Date)
   - Penguin **order branch**: find header via marker columns (line 15 here,
     don't hardcode); title=Description, qty=Qty, capture Price/Discount %/
     Net Value/Net Amount/Order Status
   - BOM tolerance on the parser side (`utf-8-sig` decode already in views,
     but parser-level is untested for order files)
   - Quote-aware parsing via `csv` module everywhere (Penguin Description
     has quoted commas)
2. **`core.py`**
   - `record_type` DDL + constraint swap (explicit drop-old on existing DB)
   - `import_week()`: `ON CONFLICT` target → `(distributor, record_type, week_date)`
   - `nightwatch_sales` DDL + `import_sales_week()` (upsert on week+order_id)
   - `nightwatch_series_map` DDL + fuzzy matcher + `get_series_performance()`
     + `link_series()`
   - `get_week_lines()` accepts `record_type`
   - `delete_week()` / `purge_all()` handle the two new tables
   - Over-order flag logic in `get_series_performance()`
3. **`views.py`** + templates
   - Extend core imports (lines 14–24)
   - `NightwatchImport.post()`: route Whatnot files → `import_sales_week()`;
     distributor files → `import_week()` with `record_type` from filename
   - New **`NightwatchSeries`** view at `/nightwatch/series/`: week-range
     picker, sell-through table, over-order flags, unmatched-series matcher
     with top-3 candidates + one-click link (template `series.html`)
   - `NightwatchWeek.get()` passes `record_type`
   - Export `NightwatchSeries` from `cabal/apps/__init__.py` (lines 8–15,
     `__all__` 33–39) + route in `cabal/urls.py` near lines 72–77
4. **Hub page** (`nightwatch.html`): "Popular Series" card + Whatnot sales
   section in the weeks list
5. **Verification against the 9 real files in `data/`**:
   parser-level first (each file → expected row count: lunar order 1209,
   penguin order 1209, Whatnot 222 rows / 126 SKUs), then real import +
   `get_series_performance()` query sanity check

## Codebase Anchors (verified this session)

`parsers.py`: `find_header_row()` (line 26), `get_join_key()` (128),
`parse_lunar()` (150), `_dedup_lunar()` (225), `parse_penguin()` (277),
`_dedup_penguin()` (355), `compute_content_hash()` (443), `parse_csv_file()` (453)

`core.py`: `_ensure_db_tables()` (30; DDL 30–86, weeks constraint at 51),
`import_week()` (93–188, upsert at 168), `get_all_weeks()` (195),
`get_week_lines()` (222), `get_overlap()` (263), `get_lunar_trends()` (309),
`get_penguin_trends()` (363), `delete_week()` (417), `purge_all()` (432)

`views.py`: core imports 14–24, hub 34–53, `NightwatchImport.post()` 76–172
(upload loop 130–163, `utf-8-sig` decode line 133), `NightwatchWeek.get()` 215–217

`_ensure_db_tables()` is once-per-process (`_tables_ensured` + `threading.Lock`);
any new DDL goes inside it.

## URLs

- `/nightwatch/` — hub
- `/nightwatch/import/` — import + week management (GET/POST)
- `/nightwatch/week/<int:pk>/` — single-week snapshot
- `/nightwatch/lunar/`, `/nightwatch/penguin/` — dashboards
- `/nightwatch/overlap/` — cross-distributor overlap
- `/nightwatch/series/` — **v2** Popular Series (ordered vs sold, over-order flags)

## Out of Scope (v2)

- Real forecasting — still thin data; Popular Series is the first real tool
- Auto series-name normalization beyond fuzzy matching — manual links are the
  escape hatch by design

## Context budget (read this if resuming in a fresh session)

The model runs at a **32,768-token hard ceiling** (Ollama `CONTEXT=32768`;
RTX 4090 VRAM-bound — only ~1.7GB free of 24GB, 27B model resident).
Compaction is tuned (`compaction.keep.tokens = 15000` in
`~/.config/opencode/opencode.jsonc`). To keep compaction rare and cheap:

- Keep each turn's work small and focused (one file / one step at a time)
- **Do not paste whole files into chat** — anchor on function names and
  targeted `grep`/`read` slices instead
- This file is the single source of truth for v2 state; re-read it at the
  top of every session before touching code
