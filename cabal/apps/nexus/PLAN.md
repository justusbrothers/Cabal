# Nexus Refactoring Plan

Created: 2026-12-04
Status: Draft — nothing below has been implemented yet.

## Scope
App: `cabal/apps/nexus/` (UPC validator / distributor CSV cleaner)
Files: `core.py`, `csv.py`, `excel.py`, `attach_image.py`, plus `cabal/static/cabal/js/nexus/*`

---

## Priority 1 — Correctness & Robustness

### 1.1 Session bloat (`core.py` → `excel.py`)
**Problem:** `request.session["lunar_data_frame"]` stores the *entire* dataframe as JSON
(`data_frame.to_json(orient="split")`). Large distributor files (10k+ rows) will blow past
session backend limits (cookie-based sessions cap ~4KB; DB/cache sessions can be evicted or slow).
`excel.py` blindly trusts whatever is in the session.

**Plan:**
- [ ] Don't store the full frame in the session. Options (pick one):
  - Store only a preview subset (first N rows) in session for the UI, and re-process the
    uploaded file on demand via a signed, short-lived token referencing a temp file.
  - Or: write the processed frame to a temp file / cache keyed by a UUID stored in session,
    with TTL cleanup.
- [ ] In `excel.py`, validate the session payload structure before `pd.read_json`
  (required columns present, non-empty) and return a clean 400 instead of a 500.

### 1.2 CSV header sniffing (`csv.py`)
**Problem:** Vendor detection ("Penguin" vs "Lunar") is done by fragile substring matching
on headers ("isbn", "carton #", "Code,"). Any vendor renaming a column silently misroutes
the file into the wrong parser.

**Plan:**
- [ ] Replace ad-hoc sniffing with an explicit vendor-profile dict:
  `{vendor: {required_headers: [...], optional_headers: [...], column_map: {...}}}`.
- [ ] Fail loudly (render an error to the user) when *required* headers are missing,
  instead of guessing.
- [ ] Normalize headers once at ingestion (strip, lowercase, collapse whitespace) so all
  downstream matching is against a canonical form.

### 1.3 Sorting performance (`csv.py`)
**Problem:** `grouped.apply(..., axis=1)` with `build_sort_tuple` is row-by-row; slow on
large files.

**Plan:**
- [ ] Replace with vectorized string operations (build sort keys with
  `df["col"].str.zfill/pad` + `groupby(...).cumcount()` or multi-key `sort_values`).
- [ ] Keep the existing smoke tests green; add a fixture file with a bundle-heavy Penguin
  CSV to lock behavior.

---

## Priority 2 — Security

### 2.1 SSRF in `attach_image.py`
**Problem:** Server fetches arbitrary client-supplied URLs (`requests.get(image_url, timeout=10)`).
Any authenticated user can make our server hit internal hosts (169.254.169.254, 10.x, localhost admin
panels, etc.) — classic SSRF.

**Plan:**
- [ ] Domain allowlist for image hosts (e.g. comic CDN / distributor domains). Reject anything else.
- [ ] Resolve the hostname and reject private/loopback/link-local IPs (covers DNS rebinding-ish cases).
- [ ] Enforce response size limit (stream with `Content-Length` check + read cap) and
      validate `Content-Type` is an image.
- [ ] Consider requiring staff/manager permission for part mutation, not just `IsAuthenticated`.

### 2.2 Trust in session data (`excel.py`)
- [ ] Covered by 1.1 — validate shape before use.

---

## Priority 3 — Frontend (lower risk, do after backend)

### 3.1 Global state (`_config.js`, `_matrix_table.js`, `_batch_processor.js`, `_comic_lookup.js`)
**Problem:** Heavy `window.*` globals (`previewRows`, `variantGroups`, `isPenguinFile`, column
indices). Hard to test, easy to step on.

**Plan:**
- [ ] Wrap nexus JS in one IIFE/namespace (`CabalNexus`); keep the globals as a compatibility
  shim only if template-inline scripts depend on them.
- [ ] Don't rip this out piecemeal — do it as a single pass once backend contract is stable.

### 3.2 Hardcoded IDs (`_config.js` PUBLISHER_REGISTRY)
**Problem:** `catId` / `locId` values (e.g. DC → catId 3, locId 91) are hardcoded in JS.
If InvenTree category/location PKs change, classification silently breaks.

**Plan:**
- [ ] Serve the publisher registry from the backend (Django context or an API endpoint) so
  IDs resolve against live data, or look up by slug/name at runtime.

### 3.3 Logging noise
- [ ] `_comic_lookup.js` / `_batch_processor.js` are full of `console.log` with emoji.
  Gate behind a `debug` flag (e.g. `?nexus_debug=1` or `localStorage`).

---

## Testing plan
- [ ] Extend `tests/test_nexus_excel.py` style smoke tests:
  - fixture-based tests for `process_csv_file`: Lunar sample, Penguin sample, malformed sample.
  - boundary tests: empty file, missing UPC column, duplicate UPCs.
  - session-payload validation tests once 1.1 lands.
- [ ] Add a perf sanity check for csv.py on a 10k-row fixture (assert < N seconds) once
  1.3 lands.

## Suggested order of work
1. **2.1 SSRF allowlist** — small, self-contained, real security win.
2. **1.1 + 2.2 session storage** — fixes the most likely production failure (big files).
3. **1.2 header sniffing** — needs vendor samples to test against.
4. **1.3 vectorized sort** — after tests from 1.2 exist.
5. **3.x frontend** — last, once the backend contract is settled.