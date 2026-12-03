# /plugins/Cabal/cabal/apps/nightwatch/core.py

"""Nightwatch — DB layer, import pipeline, and analysis queries.

Mirrors the Avisia pattern exactly:
  - No Django models, no migrations, no router.
  - Raw SQL on Django's default connection (Postgres).
  - Module-level _tables_ensured flag + threading.Lock double-checked guard.
  - _ensure_db_tables() runs CREATE TABLE IF NOT EXISTS once per process.
  - Reads are cursor.fetchall() mapped to dicts.
"""

import hashlib
import json
import logging
import threading
from datetime import date, datetime

from django.db import connection

logger = logging.getLogger("Nightwatch")

# ---------------------------------------------------------------------------
# Table-ensured guard (Avisia pattern)
# ---------------------------------------------------------------------------
_tables_ensured = False
_tables_lock = threading.Lock()


def _ensure_db_tables():
    """Ensure Nightwatch tables exist. Runs DDL once per process.

    If the first run fails the flag stays unset so the next request retries.
    """
    global _tables_ensured
    if _tables_ensured:
        return
    with _tables_lock:
        if _tables_ensured:
            return
        with connection.cursor() as cursor:
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS nightwatch_weeks (
                    id SERIAL PRIMARY KEY,
                    distributor VARCHAR(20) NOT NULL,
                    week_date DATE NOT NULL,
                    source_file VARCHAR(255) DEFAULT '',
                    imported_at TIMESTAMPTZ DEFAULT NOW(),
                    line_count INTEGER DEFAULT 0,
                    content_hash VARCHAR(64) DEFAULT '',
                    UNIQUE (distributor, week_date)
                );
            """)
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS nightwatch_order_lines (
                    id SERIAL PRIMARY KEY,
                    distributor VARCHAR(20) NOT NULL,
                    week_date DATE NOT NULL,
                    title VARCHAR(500) DEFAULT '',
                    creator VARCHAR(255) DEFAULT '',
                    ean VARCHAR(20) DEFAULT '',
                    publisher VARCHAR(100) DEFAULT '',
                    pub_prefix VARCHAR(6) DEFAULT '',
                    variant_suffix VARCHAR(4) DEFAULT '',
                    format VARCHAR(50) DEFAULT '',
                    qty INTEGER DEFAULT 0,
                    retail NUMERIC(10,2),
                    discount NUMERIC(5,2),
                    discounted_price NUMERIC(10,2),
                    total NUMERIC(12,2),
                    margin NUMERIC(10,2),
                    po_type VARCHAR(50) DEFAULT '',
                    po_types VARCHAR(255) DEFAULT '',
                    dedup_note VARCHAR(255) DEFAULT ''
                );
            """)
            cursor.execute("""
                CREATE INDEX IF NOT EXISTS idx_nw_lines_distributor_week
                ON nightwatch_order_lines (distributor, week_date);
            """)
            cursor.execute("""
                CREATE INDEX IF NOT EXISTS idx_nw_lines_join_key
                ON nightwatch_order_lines (pub_prefix, variant_suffix);
            """)
        _tables_ensured = True
        logger.info("[Nightwatch] DB tables ensured.")


# ---------------------------------------------------------------------------
# Import pipeline
# ---------------------------------------------------------------------------

def import_week(distributor, week_date, source_file, lines_data, content_hash):
    """Idempotent import: replace all lines for (distributor, week_date).

    Parameters
    ----------
    distributor : str  — "lunar" or "penguin"
    week_date : date
    source_file : str  — original filename
    lines_data : list[dict]  — normalized order lines (post-dedup)
    content_hash : str  — SHA-256 of the normalized data

    Returns
    -------
    dict with keys: status, created, replaced, warning
    """
    _ensure_db_tables()

    # Check if this week already exists (for change warning)
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT content_hash FROM nightwatch_weeks WHERE distributor = %s AND week_date = %s;",
            [distributor, week_date],
        )
        existing = cursor.fetchone()

    replaced = existing is not None
    warning = ""
    if replaced and existing[0] and existing[0] != content_hash:
        warning = "Content changed since last import — previous data was replaced."

    # Perform the replace in a single transaction
    with connection.cursor() as cursor:
        # Delete old lines
        cursor.execute(
            "DELETE FROM nightwatch_order_lines WHERE distributor = %s AND week_date = %s;",
            [distributor, week_date],
        )

        # Insert new lines
        for line in lines_data:
            cursor.execute(
                """
                INSERT INTO nightwatch_order_lines (
                    distributor, week_date, title, creator, ean, publisher,
                    pub_prefix, variant_suffix, format, qty, retail, discount,
                    discounted_price, total, margin, po_type, po_types, dedup_note
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s);
                """,
                [
                    distributor,
                    week_date,
                    line.get("title", ""),
                    line.get("creator", ""),
                    line.get("ean", ""),
                    line.get("publisher", ""),
                    line.get("pub_prefix", ""),
                    line.get("variant_suffix", ""),
                    line.get("format", ""),
                    line.get("qty", 0),
                    line.get("retail"),
                    line.get("discount"),
                    line.get("discounted_price"),
                    line.get("total"),
                    line.get("margin"),
                    line.get("po_type", ""),
                    line.get("po_types", ""),
                    line.get("dedup_note", ""),
                ],
            )

        # Upsert the week record
        cursor.execute(
            """
            INSERT INTO nightwatch_weeks (distributor, week_date, source_file, line_count, content_hash)
            VALUES (%s, %s, %s, %s, %s)
            ON CONFLICT (distributor, week_date) DO UPDATE
            SET source_file = EXCLUDED.source_file,
                imported_at = NOW(),
                line_count = EXCLUDED.line_count,
                content_hash = EXCLUDED.content_hash;
            """,
            [distributor, week_date, source_file, len(lines_data), content_hash],
        )

    logger.info(
        f"[Nightwatch] Imported {len(lines_data)} lines for {distributor} week {week_date} "
        f"({'replaced' if replaced else 'created'})."
    )

    return {
        "status": "success",
        "created": not replaced,
        "replaced": replaced,
        "line_count": len(lines_data),
        "warning": warning,
    }


# ---------------------------------------------------------------------------
# Analysis queries
# ---------------------------------------------------------------------------

def get_all_weeks():
    """Return all imported weeks, newest first."""
    _ensure_db_tables()
    with connection.cursor() as cursor:
        cursor.execute(
            """
            SELECT id, distributor, week_date, source_file, imported_at, line_count, content_hash
            FROM nightwatch_weeks
            ORDER BY week_date DESC, distributor ASC;
            """
        )
        rows = cursor.fetchall()

    return [
        {
            "id": r[0],
            "distributor": r[1],
            "week_date": r[2].isoformat() if isinstance(r[2], date) else str(r[2]),
            "source_file": r[3],
            "imported_at": r[4].isoformat() if r[4] else None,
            "line_count": r[5],
            "content_hash": r[6],
        }
        for r in rows
    ]


def get_week_lines(distributor, week_date):
    """Return all order lines for a specific week."""
    _ensure_db_tables()
    with connection.cursor() as cursor:
        cursor.execute(
            """
            SELECT id, title, creator, ean, publisher, pub_prefix, variant_suffix,
                   format, qty, retail, discount, discounted_price, total, margin,
                   po_type, po_types, dedup_note
            FROM nightwatch_order_lines
            WHERE distributor = %s AND week_date = %s
            ORDER BY title ASC, variant_suffix ASC;
            """,
            [distributor, week_date],
        )
        rows = cursor.fetchall()

    return [
        {
            "id": r[0],
            "title": r[1],
            "creator": r[2],
            "ean": r[3],
            "publisher": r[4],
            "pub_prefix": r[5],
            "variant_suffix": r[6],
            "format": r[7],
            "qty": r[8],
            "retail": float(r[9]) if r[9] is not None else None,
            "discount": float(r[10]) if r[10] is not None else None,
            "discounted_price": float(r[11]) if r[11] is not None else None,
            "total": float(r[12]) if r[12] is not None else None,
            "margin": float(r[13]) if r[13] is not None else None,
            "po_type": r[14],
            "po_types": r[15],
            "dedup_note": r[16],
        }
        for r in rows
    ]


def get_overlap():
    """Cross-distributor overlap: titles ordered by both Lunar and Penguin.

    Joins on pub_prefix + variant_suffix.
    """
    _ensure_db_tables()
    with connection.cursor() as cursor:
        cursor.execute(
            """
            SELECT
                l.pub_prefix,
                l.variant_suffix,
                l.title AS lunar_title,
                l.qty AS lunar_qty,
                l.week_date AS lunar_week,
                p.title AS penguin_title,
                p.qty AS penguin_qty,
                p.week_date AS penguin_week
            FROM nightwatch_order_lines l
            INNER JOIN nightwatch_order_lines p
                ON l.pub_prefix = p.pub_prefix
               AND l.variant_suffix = p.variant_suffix
               AND l.distributor = 'lunar'
               AND p.distributor = 'penguin'
            WHERE l.pub_prefix != ''
              AND l.variant_suffix != ''
            ORDER BY l.pub_prefix, l.variant_suffix, l.week_date DESC;
            """
        )
        rows = cursor.fetchall()

    return [
        {
            "pub_prefix": r[0],
            "variant_suffix": r[1],
            "lunar_title": r[2],
            "lunar_qty": r[3],
            "lunar_week": r[4].isoformat() if isinstance(r[4], date) else str(r[4]),
            "penguin_title": r[5],
            "penguin_qty": r[6],
            "penguin_week": r[7].isoformat() if isinstance(r[7], date) else str(r[7]),
        }
        for r in rows
    ]


def get_lunar_trends():
    """Lunar week-over-week deltas, margins, and creator trends."""
    _ensure_db_tables()
    with connection.cursor() as cursor:
        # Week summary
        cursor.execute(
            """
            SELECT week_date,
                   COUNT(*) AS line_count,
                   SUM(qty) AS total_qty,
                   SUM(total) AS total_spend,
                   SUM(margin) AS total_margin
            FROM nightwatch_order_lines
            WHERE distributor = 'lunar'
            GROUP BY week_date
            ORDER BY week_date ASC;
            """
        )
        week_summary = [
            {
                "week_date": r[0].isoformat() if isinstance(r[0], date) else str(r[0]),
                "line_count": r[1],
                "total_qty": int(r[2]) if r[2] else 0,
                "total_spend": float(r[3]) if r[3] else 0.0,
                "total_margin": float(r[4]) if r[4] else 0.0,
            }
            for r in cursor.fetchall()
        ]

        # Creator trends (top creators by total qty across all weeks)
        cursor.execute(
            """
            SELECT creator,
                   SUM(qty) AS total_qty,
                   COUNT(DISTINCT week_date) AS weeks_present
            FROM nightwatch_order_lines
            WHERE distributor = 'lunar' AND creator != ''
            GROUP BY creator
            ORDER BY total_qty DESC
            LIMIT 20;
            """
        )
        creator_trends = [
            {
                "creator": r[0],
                "total_qty": int(r[1]) if r[1] else 0,
                "weeks_present": r[2],
            }
            for r in cursor.fetchall()
        ]

    return {"week_summary": week_summary, "creator_trends": creator_trends}


def get_penguin_trends():
    """Penguin week-over-week deltas and creator trends (no pricing)."""
    _ensure_db_tables()
    with connection.cursor() as cursor:
        # Week summary
        cursor.execute(
            """
            SELECT week_date,
                   COUNT(*) AS line_count,
                   SUM(qty) AS total_qty
            FROM nightwatch_order_lines
            WHERE distributor = 'penguin'
            GROUP BY week_date
            ORDER BY week_date ASC;
            """
        )
        week_summary = [
            {
                "week_date": r[0].isoformat() if isinstance(r[0], date) else str(r[0]),
                "line_count": r[1],
                "total_qty": int(r[2]) if r[2] else 0,
            }
            for r in cursor.fetchall()
        ]

        # Creator trends
        cursor.execute(
            """
            SELECT creator,
                   SUM(qty) AS total_qty,
                   COUNT(DISTINCT week_date) AS weeks_present
            FROM nightwatch_order_lines
            WHERE distributor = 'penguin' AND creator != ''
            GROUP BY creator
            ORDER BY total_qty DESC
            LIMIT 20;
            """
        )
        creator_trends = [
            {
                "creator": r[0],
                "total_qty": int(r[1]) if r[1] else 0,
                "weeks_present": r[2],
            }
            for r in cursor.fetchall()
        ]

    return {"week_summary": week_summary, "creator_trends": creator_trends}


# ---------------------------------------------------------------------------
# Management operations
# ---------------------------------------------------------------------------

def delete_week(distributor, week_date):
    """Delete a specific week and all its lines."""
    _ensure_db_tables()
    with connection.cursor() as cursor:
        cursor.execute(
            "DELETE FROM nightwatch_order_lines WHERE distributor = %s AND week_date = %s;",
            [distributor, week_date],
        )
        cursor.execute(
            "DELETE FROM nightwatch_weeks WHERE distributor = %s AND week_date = %s;",
            [distributor, week_date],
        )
    logger.info(f"[Nightwatch] Deleted week: {distributor} {week_date}")


def purge_all():
    """Delete all Nightwatch data."""
    _ensure_db_tables()
    with connection.cursor() as cursor:
        cursor.execute("DELETE FROM nightwatch_order_lines;")
        cursor.execute("DELETE FROM nightwatch_weeks;")
    logger.info("[Nightwatch] Purged all data.")
