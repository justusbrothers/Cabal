# /plugins/Cabal/cabal/apps/nightwatch/parsers.py

"""Nightwatch — CSV parsing, normalization, dedup, and join-key extraction.

Handles both Lunar and Penguin distributor exports.
Does NOT reuse nexus/csv.py's broken is_penguin sniffer.
"""

import hashlib
import json
import logging
import re
from datetime import date, datetime

logger = logging.getLogger("Nightwatch")

# ---------------------------------------------------------------------------
# Header row detection
# ---------------------------------------------------------------------------

# Column markers that indicate a valid header row for each distributor
_LUNAR_HEADER_MARKERS = {"code", "title", "qty", "upc", "in-store date", "po number"}
_PENGUIN_HEADER_MARKERS = {"carton #", "title", "isbn", "on sale", "quantity", "author"}


def find_header_row(lines):
    """Scan lines to find the header row index.

    Returns (header_index, distributor) where distributor is "lunar" or "penguin".
    Raises ValueError if no header is found.
    """
    for i, line in enumerate(lines):
        stripped = line.strip().lower()
        if not stripped:
            continue

        # Split on comma to get column names
        cols = [c.strip().lower() for c in stripped.split(",")]

        # Check Lunar markers (need at least 3 matches)
        lunar_hits = sum(1 for m in _LUNAR_HEADER_MARKERS if m in cols)
        if lunar_hits >= 3:
            logger.debug(f"[Nightwatch Parser] Lunar header found at line {i}: {cols}")
            return i, "lunar"

        # Check Penguin markers (need at least 3 matches)
        penguin_hits = sum(1 for m in _PENGUIN_HEADER_MARKERS if m in cols)
        if penguin_hits >= 3:
            logger.debug(f"[Nightwatch Parser] Penguin header found at line {i}: {cols}")
            return i, "penguin"

    raise ValueError(
        "Could not detect a valid header row. "
        "Expected Lunar markers (Code, Title, Qty, UPC, In-Store Date, PO Number) "
        "or Penguin markers (Carton #, Title, ISBN, On Sale, Quantity, Author)."
    )


# ---------------------------------------------------------------------------
# PO type normalization
# ---------------------------------------------------------------------------

_PO_TYPE_PATTERNS = [
    (re.compile(r"^\s*reg\b", re.IGNORECASE), "reg"),
    (re.compile(r"^\s*sub\b", re.IGNORECASE), "sub"),
    (re.compile(r"^\s*(r?foc|foc)\b", re.IGNORECASE), "foc"),
    (re.compile(r"^\s*sale\s*books?\b", re.IGNORECASE), "sale-books"),
]


def normalize_po_type(raw):
    """Normalize a raw PO Number string to a canonical type.

    Examples:
        "reg 11/11"  → "reg"
        "Reg 10-26"  → "reg"
        "sub 11-2"   → "sub"
        "Rfoc 11-2"  → "foc"
        "foc-08-24"  → "foc"
        "FOC 9/28"   → "foc"
        "sale books" → "sale-books"
    """
    if not raw or not raw.strip():
        return ""
    raw = raw.strip()
    for pattern, canonical in _PO_TYPE_PATTERNS:
        if pattern.search(raw):
            return canonical
    # Fallback: return lowercased raw
    return raw.lower()


# ---------------------------------------------------------------------------
# Cover label normalization (Penguin)
# ---------------------------------------------------------------------------

_COVER_LABEL_MAP = {
    "cvr a": "Cover A",
    "cvr b": "Cover B",
    "cvr c": "Cover C",
    "cvr d": "Cover D",
    "cvr e": "Cover E",
    "cover a": "Cover A",
    "cover b": "Cover B",
    "cover c": "Cover C",
    "cover d": "Cover D",
    "cover e": "Cover E",
    "a": "Cover A",
    "b": "Cover B",
    "c": "Cover C",
    "d": "Cover D",
    "e": "Cover E",
}


def normalize_cover_label(raw):
    """Normalize inconsistent cover labels (CVR A, Cover A, A → Cover A)."""
    if not raw:
        return ""
    key = raw.strip().lower()
    return _COVER_LABEL_MAP.get(key, raw.strip())


# ---------------------------------------------------------------------------
# Cross-distributor join key
# ---------------------------------------------------------------------------

def get_join_key(ean):
    """Extract (pub_prefix, variant_suffix) from a 13-digit EAN.

    pub_prefix = first 6 digits (publisher code)
    variant_suffix = last 4 digits (variant identifier)

    Returns ("", "") if the EAN is too short or invalid.
    """
    if not ean:
        return "", ""
    ean = re.sub(r"\D", "", str(ean))
    if len(ean) < 10:
        return "", ""
    pub_prefix = ean[:6]
    variant_suffix = ean[-4:]
    return pub_prefix, variant_suffix


# ---------------------------------------------------------------------------
# Lunar parser
# ---------------------------------------------------------------------------

def parse_lunar(lines, header_idx):
    """Parse a Lunar CSV into a list of normalized line dicts.

    Expected columns (after header):
        Code, Title, Qty, Retail, Discount, Discounted Price, Total,
        UPC, PO Number, In-Store Date, Item Category, Country of Origin
    """
    import csv
    import io

    # Reconstruct the CSV from header onward
    csv_text = "\n".join(lines[header_idx:])
    reader = csv.DictReader(io.StringIO(csv_text))

    raw_rows = []
    for row in reader:
        # Skip completely empty rows
        if not any(v and v.strip() for v in row.values()):
            continue
        raw_rows.append(row)

    logger.debug(f"[Nightwatch Parser] Lunar: {len(raw_rows)} raw rows parsed.")

    # Determine the week date (most common In-Store Date)
    week_date = _extract_most_common_date(raw_rows, "In-Store Date")

    # Normalize each row
    normalized = []
    for row in raw_rows:
        title = (row.get("Title") or "").strip()
        code = (row.get("Code") or "").strip()
        upc = (row.get("UPC") or "").strip()
        qty = _safe_int(row.get("Qty"))
        retail = _safe_float(row.get("Retail"))
        discount = _safe_float(row.get("Discount"))
        discounted_price = _safe_float(row.get("Discounted Price"))
        total = _safe_float(row.get("Total"))
        po_raw = (row.get("PO Number") or "").strip()
        po_type = normalize_po_type(po_raw)

        # Margin = Retail - Discounted Price
        margin = None
        if retail is not None and discounted_price is not None:
            margin = round(retail - discounted_price, 2)

        # Join key
        ean = upc or code
        pub_prefix, variant_suffix = get_join_key(ean)

        normalized.append({
            "title": title,
            "creator": "",  # Lunar doesn't have a creator column
            "ean": ean,
            "publisher": "",
            "pub_prefix": pub_prefix,
            "variant_suffix": variant_suffix,
            "format": "Comic Book",
            "qty": qty,
            "retail": retail,
            "discount": discount,
            "discounted_price": discounted_price,
            "total": total,
            "margin": margin,
            "po_type": po_type,
            "po_types": po_type,
            "dedup_note": "",
        })

    # Within-file dedup: aggregate reg+sub rows for same SKU
    normalized = _dedup_lunar(normalized)

    logger.debug(f"[Nightwatch Parser] Lunar: {len(normalized)} lines after dedup.")
    return normalized, week_date


def _dedup_lunar(lines):
    """Aggregate Lunar rows that share the same EAN/Code.

    When multiple PO types (reg, sub) exist for the same SKU, merge them:
    - qty is summed
    - po_types lists all types
    - dedup_note explains the merge
    - pricing fields take the max (retail) or first (discounted_price)
    """
    from collections import OrderedDict

    groups = OrderedDict()
    for line in lines:
        key = line["ean"] or line["title"].lower()
        if key not in groups:
            groups[key] = line.copy()
        else:
            existing = groups[key]
            existing["qty"] = (existing["qty"] or 0) + (line["qty"] or 0)

            # Merge PO types
            existing_types = set(filter(None, existing["po_types"].split(",")))
            new_type = line["po_type"]
            if new_type and new_type not in existing_types:
                existing_types.add(new_type)
            existing["po_types"] = ",".join(sorted(existing_types))
            existing["po_type"] = existing["po_types"]

            # Sum totals
            if line["total"] is not None:
                existing["total"] = (existing["total"] or 0) + line["total"]

            # Keep max retail
            if line["retail"] is not None and (
                existing["retail"] is None or line["retail"] > existing["retail"]
            ):
                existing["retail"] = line["retail"]

            # Recalculate margin
            if existing["retail"] is not None and existing["discounted_price"] is not None:
                existing["margin"] = round(existing["retail"] - existing["discounted_price"], 2)

            # Note the dedup
            existing["dedup_note"] = f"Merged {len(existing_types)} PO type(s)"

    return list(groups.values())


# ---------------------------------------------------------------------------
# Penguin parser
# ---------------------------------------------------------------------------

def parse_penguin(lines, header_idx):
    """Parse a Penguin CSV into a list of normalized line dicts.

    Expected columns (after header):
        Carton #, Title, Author, ISBN, Format, On Sale, Carton Qty, Quantity

    Note: No pricing columns exist in Penguin exports.
    """
    import csv
    import io

    csv_text = "\n".join(lines[header_idx:])
    reader = csv.DictReader(io.StringIO(csv_text))

    raw_rows = []
    for row in reader:
        if not any(v and v.strip() for v in row.values()):
            continue
        raw_rows.append(row)

    logger.debug(f"[Nightwatch Parser] Penguin: {len(raw_rows)} raw rows parsed.")

    # Determine the week date (most common On Sale date)
    week_date = _extract_most_common_date(raw_rows, "On Sale")

    # Normalize each row
    normalized = []
    for row in raw_rows:
        title_raw = (row.get("Title") or "").strip()
        author_raw = (row.get("Author") or "").strip()
        isbn = (row.get("ISBN") or "").strip()
        fmt = (row.get("Format") or "").strip()
        qty = _safe_int(row.get("Quantity"))

        # Normalize cover label from title (e.g. "BATMAN 100 CVR A" → extract "CVR A")
        cover_match = re.search(r"\b(CVR\s+[A-E]|Cover\s+[A-E]|[A-E])\s*$", title_raw, re.IGNORECASE)
        cover_label = ""
        if cover_match:
            cover_label = normalize_cover_label(cover_match.group(1))
            # Strip the cover label from the title for cleaner display
            title_clean = title_raw[: cover_match.start()].strip()
        else:
            title_clean = title_raw

        # Creator: first entry in comma-joined Author list
        creator = ""
        if author_raw:
            creator = author_raw.split(",")[0].strip()

        # Join key
        pub_prefix, variant_suffix = get_join_key(isbn)

        normalized.append({
            "title": title_clean,
            "creator": creator,
            "ean": isbn,
            "publisher": "",
            "pub_prefix": pub_prefix,
            "variant_suffix": variant_suffix,
            "format": fmt or "Comic Book",
            "qty": qty,
            "retail": None,
            "discount": None,
            "discounted_price": None,
            "total": None,
            "margin": None,
            "po_type": "",
            "po_types": "",
            "dedup_note": f"Cover: {cover_label}" if cover_label else "",
        })

    # Within-file dedup for Penguin: same ISBN → sum qty
    normalized = _dedup_penguin(normalized)

    logger.debug(f"[Nightwatch Parser] Penguin: {len(normalized)} lines after dedup.")
    return normalized, week_date


def _dedup_penguin(lines):
    """Aggregate Penguin rows with the same ISBN."""
    from collections import OrderedDict

    groups = OrderedDict()
    for line in lines:
        key = line["ean"] or line["title"].lower()
        if key not in groups:
            groups[key] = line.copy()
        else:
            existing = groups[key]
            existing["qty"] = (existing["qty"] or 0) + (line["qty"] or 0)
            existing["dedup_note"] = "Merged duplicate ISBN rows"

    return list(groups.values())


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _safe_int(val):
    """Safely convert to int, returning 0 on failure."""
    if val is None:
        return 0
    try:
        return int(float(str(val).replace(",", "").strip()))
    except (ValueError, TypeError):
        return 0


def _safe_float(val):
    """Safely convert to float, returning None on failure."""
    if val is None:
        return None
    try:
        cleaned = str(val).replace("$", "").replace(",", "").strip()
        if not cleaned or cleaned.lower() in ("", "n/a", "null", "none"):
            return None
        return round(float(cleaned), 2)
    except (ValueError, TypeError):
        return None


def _extract_most_common_date(rows, date_col):
    """Find the most common date value in a column and parse it to a date object."""
    from collections import Counter

    dates = []
    for row in rows:
        raw = (row.get(date_col) or "").strip()
        if not raw:
            continue
        parsed = _parse_date_flexible(raw)
        if parsed:
            dates.append(parsed)

    if not dates:
        return date.today()

    counter = Counter(dates)
    most_common = counter.most_common(1)[0][0]
    return most_common


def _parse_date_flexible(raw):
    """Try multiple date formats to parse a date string."""
    formats = [
        "%Y-%m-%d",
        "%m/%d/%Y",
        "%m-%d-%Y",
        "%d/%m/%Y",
        "%B %d, %Y",
        "%b %d, %Y",
        "%Y/%m/%d",
    ]
    for fmt in formats:
        try:
            return datetime.strptime(raw.strip(), fmt).date()
        except ValueError:
            continue
    return None


# ---------------------------------------------------------------------------
# Content hash
# ---------------------------------------------------------------------------

def compute_content_hash(lines_data):
    """Compute a SHA-256 hash of the normalized line data for change detection."""
    serialized = json.dumps(lines_data, sort_keys=True, default=str)
    return hashlib.sha256(serialized.encode("utf-8")).hexdigest()


# ---------------------------------------------------------------------------
# Top-level parse entry point
# ---------------------------------------------------------------------------

def parse_csv_file(file_content, filename=""):
    """Parse a distributor CSV file and return (lines_data, week_date, distributor).

    Parameters
    ----------
    file_content : str  — full text content of the CSV
    filename : str  — original filename (for logging)

    Returns
    -------
    tuple of (list[dict], date, str)
    """
    lines = file_content.splitlines()
    logger.info(f"[Nightwatch Parser] Parsing file: {filename} ({len(lines)} lines)")

    header_idx, distributor = find_header_row(lines)

    if distributor == "lunar":
        lines_data, week_date = parse_lunar(lines, header_idx)
    else:
        lines_data, week_date = parse_penguin(lines, header_idx)

    logger.info(
        f"[Nightwatch Parser] Parsed {distributor}: {len(lines_data)} lines, week={week_date}"
    )
    return lines_data, week_date, distributor
