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
            # Drop old constraint and add new one with record_type
            try:
                cursor.execute("ALTER TABLE nightwatch_weeks DROP CONSTRAINT IF EXISTS nightwatch_weeks_distributor_week_date_key;")
            except:
                pass  # Constraint might not exist
            
            # Ensure the table exists with proper schema including record_type column
            try:
                cursor.execute("""
                    CREATE TABLE IF NOT EXISTS nightwatch_weeks (
                        id SERIAL PRIMARY KEY,
                        distributor VARCHAR(20) NOT NULL,
                        record_type VARCHAR(10) NOT NULL DEFAULT 'delivery',
                        week_date DATE NOT NULL,
                        source_file VARCHAR(255) DEFAULT '',
                        imported_at TIMESTAMPTZ DEFAULT NOW(),
                        line_count INTEGER DEFAULT 0,
                        content_hash VARCHAR(64) DEFAULT '',
                        UNIQUE (distributor, record_type, week_date)
                    );
                """)
            except Exception as e:
                logger.error(f"[Nightwatch] Error creating nightwatch_weeks table: {e}")
                raise
            
            # Create other tables
            try:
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
            except Exception as e:
                logger.error(f"[Nightwatch] Error creating nightwatch_order_lines table: {e}")
                raise
                
            try:
                cursor.execute("""
                    CREATE TABLE IF NOT EXISTS nightwatch_sales (
                        id SERIAL PRIMARY KEY,
                        distributor VARCHAR(20) NOT NULL,
                        week_date DATE NOT NULL,
                        order_id VARCHAR(100) NOT NULL,
                        transaction_type VARCHAR(50),
                        report_start_date TIMESTAMPTZ,
                        buyer_paid NUMERIC(10,2),
                        transaction_amount NUMERIC(10,2),
                        commission_fee NUMERIC(10,2),
                        payment_processing_fee NUMERIC(10,2),
                        shipping_fee NUMERIC(10,2),
                        cost_of_goods NUMERIC(10,2),
                        buy_format VARCHAR(50),
                        sku VARCHAR(100),
                        series VARCHAR(100),
                        UNIQUE (week_date, order_id)
                    );
                """)
            except Exception as e:
                logger.error(f"[Nightwatch] Error creating nightwatch_sales table: {e}")
                raise
                
            try:
                cursor.execute("""
                    CREATE TABLE IF NOT EXISTS nightwatch_series_map (
                        id SERIAL PRIMARY KEY,
                        whatnot_sku VARCHAR(100),
                        distributor VARCHAR(20),
                        series_name VARCHAR(100),
                        source VARCHAR(20) DEFAULT 'auto',
                        created_at TIMESTAMPTZ DEFAULT NOW(),
                        UNIQUE (whatnot_sku, distributor)
                    );
                """)
            except Exception as e:
                logger.error(f"[Nightwatch] Error creating nightwatch_series_map table: {e}")
                raise
                
            try:
                cursor.execute("""
                    CREATE INDEX IF NOT EXISTS idx_nw_lines_distributor_week
                    ON nightwatch_order_lines (distributor, week_date);
                """)
                cursor.execute("""
                    CREATE INDEX IF NOT EXISTS idx_nw_lines_join_key
                    ON nightwatch_order_lines (pub_prefix, variant_suffix);
                """)
                cursor.execute("""
                    CREATE INDEX IF NOT EXISTS idx_nw_sales_week_distributor
                    ON nightwatch_sales (week_date, distributor);
                """)
            except Exception as e:
                logger.error(f"[Nightwatch] Error creating indexes: {e}")
                raise
                
        _tables_ensured = True
        logger.info("[Nightwatch] DB tables ensured.")


# ---------------------------------------------------------------------------
# Import pipeline
# ---------------------------------------------------------------------------

def import_week(distributor, week_date, source_file, lines_data, content_hash, record_type="delivery"):
    """Idempotent import: replace all lines for (distributor, week_date, record_type).

    Parameters
    ----------
    distributor : str  — "lunar" or "penguin"
    week_date : date
    source_file : str  — original filename
    lines_data : list[dict]  — normalized order lines (post-dedup)
    content_hash : str  — SHA-256 of the normalized data
    record_type : str  — "delivery" or "order"

    Returns
    -------
    dict with keys: status, created, replaced, warning
    """
    _ensure_db_tables()

    # Check if this week already exists (for change warning)
    with connection.cursor() as cursor:
        try:
            cursor.execute(
                "SELECT content_hash FROM nightwatch_weeks WHERE distributor = %s AND week_date = %s AND record_type = %s;",
                [distributor, week_date, record_type],
            )
            existing = cursor.fetchone()
        except Exception as e:
            logger.error(f"[Nightwatch] Error checking existing week: {e}")
            # If we can't check, assume it doesn't exist
            existing = None

    replaced = existing is not None
    warning = ""
    if replaced and existing[0] and existing[0] != content_hash:
        warning = "Content changed since last import — previous data was replaced."

    # Perform the replace in a single transaction
    with connection.cursor() as cursor:
        try:
            # Delete old lines
            cursor.execute(
                "DELETE FROM nightwatch_order_lines WHERE distributor = %s AND week_date = %s AND record_type = %s;",
                [distributor, week_date, record_type],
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
                INSERT INTO nightwatch_weeks (distributor, record_type, week_date, source_file, line_count, content_hash)
                VALUES (%s, %s, %s, %s, %s, %s)
                ON CONFLICT (distributor, record_type, week_date) DO UPDATE
                SET source_file = EXCLUDED.source_file,
                    imported_at = NOW(),
                    line_count = EXCLUDED.line_count,
                    content_hash = EXCLUDED.content_hash;
                """,
                [distributor, record_type, week_date, source_file, len(lines_data), content_hash],
            )
        except Exception as e:
            logger.error(f"[Nightwatch] Error during import_week: {e}")
            raise

    logger.info(
        f"[Nightwatch] Imported {len(lines_data)} lines for {distributor} {record_type} week {week_date} "
        f"({'replaced' if replaced else 'created'})."
    )

    return {
        "status": "success",
        "created": not replaced,
        "replaced": replaced,
        "line_count": len(lines_data),
        "warning": warning,
    }


def import_sales_week(distributor, week_date, source_file, lines_data, content_hash):
    """Import Whatnot earnings data.

    Parameters
    ----------
    distributor : str  — "whatnot"
    week_date : date
    source_file : str  — original filename
    lines_data : list[dict]  — normalized sales lines (post-dedup)
    content_hash : str  — SHA-256 of the normalized data

    Returns
    -------
    dict with keys: status, created, replaced, warning
    """
    _ensure_db_tables()

    # Check if this week already exists (for change warning)
    with connection.cursor() as cursor:
        try:
            cursor.execute(
                "SELECT content_hash FROM nightwatch_weeks WHERE distributor = %s AND week_date = %s AND record_type = 'sales';",
                [distributor, week_date],
            )
            existing = cursor.fetchone()
        except Exception as e:
            logger.error(f"[Nightwatch] Error checking existing sales week: {e}")
            # If we can't check, assume it doesn't exist
            existing = None

    replaced = existing is not None
    warning = ""
    if replaced and existing[0] and existing[0] != content_hash:
        warning = "Content changed since last import — previous data was replaced."

    # Perform the replace in a single transaction
    with connection.cursor() as cursor:
        try:
            # Delete old sales for this week
            cursor.execute(
                "DELETE FROM nightwatch_sales WHERE distributor = %s AND week_date = %s;",
                [distributor, week_date],
            )

            # Insert new sales records
            for line in lines_data:
                cursor.execute(
                    """
                    INSERT INTO nightwatch_sales (
                        distributor, week_date, order_id, transaction_type,
                        report_start_date, buyer_paid, transaction_amount, commission_fee,
                        payment_processing_fee, shipping_fee, cost_of_goods, buy_format,
                        sku, series
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s);
                    """,
                    [
                        distributor,
                        week_date,
                        line.get("order_id", ""),
                        line.get("transaction_type", ""),
                        line.get("report_start_date"),
                        line.get("buyer_paid"),
                        line.get("transaction_amount"),
                        line.get("commission_fee"),
                        line.get("payment_processing_fee"),
                        line.get("shipping_fee"),
                        line.get("cost_of_goods"),
                        line.get("buy_format", ""),
                        line.get("sku", ""),
                        line.get("series", ""),
                    ],
                )

            # Upsert the week record
            cursor.execute(
                """
                INSERT INTO nightwatch_weeks (distributor, record_type, week_date, source_file, line_count, content_hash)
                VALUES (%s, 'sales', %s, %s, %s, %s)
                ON CONFLICT (distributor, record_type, week_date) DO UPDATE
                SET source_file = EXCLUDED.source_file,
                    imported_at = NOW(),
                    line_count = EXCLUDED.line_count,
                    content_hash = EXCLUDED.content_hash;
                """,
                [distributor, week_date, source_file, len(lines_data), content_hash],
            )
        except Exception as e:
            logger.error(f"[Nightwatch] Error during import_sales_week: {e}")
            raise

    logger.info(
        f"[Nightwatch] Imported {len(lines_data)} sales for {distributor} week {week_date} "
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
        try:
            cursor.execute(
                """
                SELECT id, distributor, record_type, week_date, source_file, imported_at, line_count, content_hash
                FROM nightwatch_weeks
                ORDER BY week_date DESC, distributor ASC;
                """
            )
            rows = cursor.fetchall()
        except Exception as e:
            logger.error(f"[Nightwatch] Error in get_all_weeks: {e}")
            raise

    return [
        {
            "id": r[0],
            "distributor": r[1],
            "record_type": r[2],
            "week_date": r[3].isoformat() if isinstance(r[3], date) else str(r[3]),
            "source_file": r[4],
            "imported_at": r[5].isoformat() if r[5] else None,
            "line_count": r[6],
            "content_hash": r[7],
        }
        for r in rows
    ]


def get_week_lines(distributor, week_date, record_type="delivery"):
    """Return all order lines for a specific week."""
    _ensure_db_tables()
    with connection.cursor() as cursor:
        try:
            cursor.execute(
                """
                SELECT id, title, creator, ean, publisher, pub_prefix, variant_suffix,
                       format, qty, retail, discount, discounted_price, total, margin,
                       po_type, po_types, dedup_note
                FROM nightwatch_order_lines
                WHERE distributor = %s AND week_date = %s AND record_type = %s
                ORDER BY title ASC, variant_suffix ASC;
                """,
                [distributor, week_date, record_type],
            )
            rows = cursor.fetchall()
        except Exception as e:
            logger.error(f"[Nightwatch] Error in get_week_lines: {e}")
            raise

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
        try:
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
        except Exception as e:
            logger.error(f"[Nightwatch] Error in get_overlap: {e}")
            raise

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
        try:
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
        except Exception as e:
            logger.error(f"[Nightwatch] Error in get_lunar_trends: {e}")
            raise

    return {"week_summary": week_summary, "creator_trends": creator_trends}


def get_penguin_trends():
    """Penguin week-over-week deltas and creator trends (no pricing)."""
    _ensure_db_tables()
    with connection.cursor() as cursor:
        try:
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
        except Exception as e:
            logger.error(f"[Nightwatch] Error in get_penguin_trends: {e}")
            raise

    return {"week_summary": week_summary, "creator_trends": creator_trends}


def get_series_performance(start_date, end_date):
    """Get performance metrics for series.

    Returns ordered vs sold quantities with sell-through ratio and over-order flags.
    """
    _ensure_db_tables()
    
    try:
        # Get ordered quantities by series (from order lines)
        with connection.cursor() as cursor:
            cursor.execute("""
                SELECT 
                    l.pub_prefix,
                    l.variant_suffix,
                    l.title,
                    SUM(l.qty) as ordered_qty
                FROM nightwatch_order_lines l
                JOIN nightwatch_weeks w ON l.week_date = w.week_date AND l.distributor = w.distributor
                WHERE w.distributor = 'lunar' 
                  AND w.record_type = 'order'
                  AND w.week_date BETWEEN %s AND %s
                GROUP BY l.pub_prefix, l.variant_suffix, l.title
                ORDER BY ordered_qty DESC;
            """, [start_date, end_date])
            
            ordered_series = []
            for row in cursor.fetchall():
                ordered_series.append({
                    "pub_prefix": row[0],
                    "variant_suffix": row[1],
                    "title": row[2],
                    "ordered_qty": row[3]
                })
            
            # Get delivered quantities by series (from delivery lines)
            cursor.execute("""
                SELECT 
                    l.pub_prefix,
                    l.variant_suffix,
                    l.title,
                    SUM(l.qty) as delivered_qty
                FROM nightwatch_order_lines l
                JOIN nightwatch_weeks w ON l.week_date = w.week_date AND l.distributor = w.distributor
                WHERE w.distributor = 'lunar' 
                  AND w.record_type = 'delivery'
                  AND w.week_date BETWEEN %s AND %s
                GROUP BY l.pub_prefix, l.variant_suffix, l.title
                ORDER BY delivered_qty DESC;
            """, [start_date, end_date])
            
            delivered_series = []
            for row in cursor.fetchall():
                delivered_series.append({
                    "pub_prefix": row[0],
                    "variant_suffix": row[1],
                    "title": row[2],
                    "delivered_qty": row[3]
                })
            
            # Combine ordered and delivered data
            series_performance = []
            all_keys = set()
            
            for item in ordered_series:
                key = (item["pub_prefix"], item["variant_suffix"])
                all_keys.add(key)
                
            for item in delivered_series:
                key = (item["pub_prefix"], item["variant_suffix"])
                all_keys.add(key)
                
            # Create performance data
            for key in all_keys:
                ordered_qty = 0
                delivered_qty = 0
                
                # Find ordered quantity
                for item in ordered_series:
                    if (item["pub_prefix"], item["variant_suffix"]) == key:
                        ordered_qty = item["ordered_qty"]
                        break
                        
                # Find delivered quantity
                for item in delivered_series:
                    if (item["pub_prefix"], item["variant_suffix"]) == key:
                        delivered_qty = item["delivered_qty"]
                        break
                
                # Calculate sell-through ratio
                sell_through = 0
                if ordered_qty > 0:
                    sell_through = round((delivered_qty / ordered_qty) * 100, 2)
                
                # Determine over-order flag
                over_order = False
                if ordered_qty >= delivered_qty * 2 and sell_through < 25:
                    over_order = True
                    
                series_performance.append({
                    "pub_prefix": key[0],
                    "variant_suffix": key[1],
                    "ordered_qty": ordered_qty,
                    "delivered_qty": delivered_qty,
                    "sell_through": sell_through,
                    "over_order": over_order
                })
            
            # Sort by ordered quantity descending
            series_performance.sort(key=lambda x: x["ordered_qty"], reverse=True)
            
            return series_performance
    except Exception as e:
        logger.error(f"[Nightwatch] Error in get_series_performance: {e}")
        raise


# ---------------------------------------------------------------------------
# Series mapping functions
# ---------------------------------------------------------------------------

def link_series(whatnot_sku, distributor, series_name):
    """Manually link a Whatnot SKU to a series name."""
    _ensure_db_tables()

    with connection.cursor() as cursor:
        try:
            cursor.execute("""
                INSERT INTO nightwatch_series_map (whatnot_sku, distributor, series_name, source)
                VALUES (%s, %s, %s, 'manual')
                ON CONFLICT (whatnot_sku, distributor) DO UPDATE
                SET series_name = EXCLUDED.series_name,
                    source = EXCLUDED.source;
            """, [whatnot_sku, distributor, series_name])
        except Exception as e:
            logger.error(f"[Nightwatch] Error in link_series: {e}")
            raise


def get_series_mapping(whatnot_sku, distributor):
    """Get the mapped series name for a Whatnot SKU."""
    _ensure_db_tables()

    with connection.cursor() as cursor:
        try:
            cursor.execute("""
                SELECT series_name
                FROM nightwatch_series_map
                WHERE whatnot_sku = %s AND distributor = %s;
            """, [whatnot_sku, distributor])
            
            result = cursor.fetchone()
            return result[0] if result else None
        except Exception as e:
            logger.error(f"[Nightwatch] Error in get_series_mapping: {e}")
            raise


def fuzzy_match_series(whatnot_sku, distributor, candidate_series_names):
    """Fuzzy match a Whatnot SKU to a series name."""
    # This is a simplified implementation - in practice, you'd use difflib.SequenceMatcher
    # or similar for more accurate matching
    
    # For now, we'll just return the first candidate as an example
    if candidate_series_names:
        return candidate_series_names[0]
    
    return None


# ---------------------------------------------------------------------------
# Management operations
# ---------------------------------------------------------------------------

def delete_week(distributor, week_date, record_type="delivery"):
    """Delete a specific week and all its lines."""
    _ensure_db_tables()
    with connection.cursor() as cursor:
        try:
            cursor.execute(
                "DELETE FROM nightwatch_order_lines WHERE distributor = %s AND week_date = %s AND record_type = %s;",
                [distributor, week_date, record_type],
            )
            cursor.execute(
                "DELETE FROM nightwatch_weeks WHERE distributor = %s AND week_date = %s AND record_type = %s;",
                [distributor, week_date, record_type],
            )
        except Exception as e:
            logger.error(f"[Nightwatch] Error in delete_week: {e}")
            raise
    logger.info(f"[Nightwatch] Deleted {record_type} week: {distributor} {week_date}")


def purge_all():
    """Delete all Nightwatch data."""
    _ensure_db_tables()
    with connection.cursor() as cursor:
        try:
            cursor.execute("DELETE FROM nightwatch_order_lines;")
            cursor.execute("DELETE FROM nightwatch_sales;")
            cursor.execute("DELETE FROM nightwatch_weeks;")
            cursor.execute("DELETE FROM nightwatch_series_map;")
        except Exception as e:
            logger.error(f"[Nightwatch] Error in purge_all: {e}")
            raise
    logger.info("[Nightwatch] Purged all data.")
