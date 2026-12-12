# PLAN: Seed dev InvenTree (test) with prod reference data

**Status:** planned, not started. Do this in a fresh session when ready.

## Problem

Dev host (`inventree-test` systemd user service, sqlite at
`/home/b/Projects/inventree-local/.local/dev-db.sqlite3`) has an **empty**
database. The Cabal spectacle ingest flow POSTs part creation to InvenTree
with hardcoded category PKs and fails:

    {"category": ["Invalid pk \"3\" - object does not exist."]}

## Root cause

`cabal/constants.py` → `PUBLISHER_REGISTRY` hardcodes **production database
primary keys** for part categories (`catId` values: 2, 3, 4, 5, 22, 23, 24,
26, 105, 107, 108, 109, 110) plus stock location ids
(`PUBLISHER_STOCK_LOCATIONS`). These PKs only exist in the prod Postgres DB.
The dev sqlite has no PartCategory rows at all, so every part creation 400s.

Do **not** "fix" this by changing the catIds in constants.py — that file is
the shared source of truth for prod and must keep matching prod PKs.

## Goal

Reproduce the prod reference data (part category tree, stock locations, and
anything else part creation touches) inside the dev sqlite **with identical
primary keys**, so the plugin code paths behave exactly like prod.

## Ground rules (hard constraints)

- **Never write to prod.** All prod access is read-only (HTTP GET or SELECT).
- Never dump prod *transactional* data (orders, parts stock, users) into dev —
  reference data only. Keeps dev small and avoids leaking prod PII/creds.
- Dev DB stays disposable: if it gets messed up, `manage.py` reset + re-seed.

## Plan

### 1. Inventory what part creation actually needs
- Read the ingest path: `cabal/apps/spectacle/core.py` (Spectacle APIView) and
  wherever it builds the InvenTree part-creation payload (`category`,
  `stock location`, possibly manufacturer parts / supplier parts).
- List every model/PK the payload references: PartCategory (pk set above),
  StockLocation (from `PUBLISHER_STOCK_LOCATIONS`), plus defaults like
  component/assembly/purchase templates if referenced.
- Confirm the exact pk set by querying prod **read-only** (see step 2) rather
  than trusting constants.py blindly.

### 2. Extract reference data from prod (read-only)
Preferred: InvenTree REST API with a **read-only token** (user must create one
on prod: Settings → API Key Token, read-only scope).
- `GET /api/part/category/?page_size=500` — capture pk, name, parent for each.
- `GET /api/stock/location/?page_size=500` — same.
- Anything else the payload needs (e.g. `/api/part/category/` subtree under
  the publisher cats).
Fallback (if API token is awkward): ssh to prod and
`pg_dump --data-only --table=part_partcategory --table=stock_location` —
still read-only, but ask the user first since it touches the prod box.

### 3. Load into dev sqlite with matching PKs
- Via `manage.py shell` on dev (env: `.local/env-dev.sh` sourced first —
  otherwise `INVENTREE_STATIC_ROOT not specified` error):
  - Create PartCategory rows with **explicit pk=** values from prod, preserving
    parent/child structure (create parents first).
  - Create StockLocation rows with explicit pks.
  - Fix `sqlite_sequence` afterwards if any autoincrement tables were
    touched: `UPDATE sqlite_sequence SET seq=<max_pk> WHERE name='<table>';`
- Write this as a repeatable script (e.g. `seed_dev_reference_data.py` run via
  `manage.py shell` or a management command in the Cabal plugin) so re-seeding
  after a dev DB reset is one command.

### 4. Verify
- Restart `inventree-test` (or not needed — ORM writes hit the same sqlite
  file; but restart to be safe): `systemctl --user restart inventree-test`.
- Replay the failing request:
  POST `http://127.0.0.1:8000/plugin/cabal/spectacle/` with
  `{"barcode":"76194139424400811","title":"Barbara Gordon: Breakout #8"}`
  (auth: admin/admin) → expect 200 and parts actually created.
- Spot-check a non-DC publisher (e.g. Marvel catId 5, indie catId 22) to make
  sure the whole registry resolves.

### 5. Follow-ups (decide later, not blocking)
- Consider making the ingest payload resolve categories **by name/path** instead
  of hardcoded PKs so dev/prod drift can't break it silently (bigger refactor,
  needs user sign-off).
- Retire `/home/b/Projects/inventree-local/.local/env.sh` (old prod-DB creds
  via ssh tunnel 127.0.0.1:15432) — still pending from earlier sessions.
- Update `restart.sh` / `AGENTS.md` / `CLAUDE.md` in inventree-local for the
  dev/prod split.

## Environment cheat-sheet

| What | Where |
|---|---|
| Dev service | `systemctl --user restart inventree-test`; logs: `journalctl --user -u inventree-test -f` |
| Dev DB | sqlite `/home/b/Projects/inventree-local/.local/dev-db.sqlite3` |
| Dev env | source `/home/b/Projects/inventree-local/.local/env-dev.sh` before any manage.py call |
| Venv | `/home/b/Projects/inventree-local/src/backend/.venv` (mokkari pinned 4.10.0) |
| Plugin | `/home/b/Sites/justusbrothers.shop/Cabal` |
| Prod | VPS `root@31.97.148.210` — **read-only access only, ask user first** |