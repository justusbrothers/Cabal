# /plugins/Cabal/cabal/apps/spectacle/mokkari_service.py

import logging
import os
import tempfile
import time
from pathlib import Path

import requests

from .services import clean_price_string, get_val

logger = logging.getLogger("Spectacle")

try:
    import mokkari
    from mokkari.sqlite_cache import SqliteCache

    MOKKARI_AVAILABLE = True
    logger.info("Spectacle: MokkariService: Mokkari integrated successfully")
except ImportError:
    SqliteCache = None
    MOKKARI_AVAILABLE = False
    logger.info(
        "Spectacle: MokkariService: Mokkari library absent, applying direct fallback calls"
    )

MOKKARI_CACHE_PATH = str(Path(tempfile.gettempdir()) / "spectacle_mokkari_cache.sqlite")


def fetch_issue_via_mokkari(
    target_upc: str,
    original_barcode: str,
    metron_user: str = None,
    metron_pass: str = None,
):
    if not MOKKARI_AVAILABLE:
        logger.error("Spectacle: MokkariService: Mokkari not available! Ruh-Roh.")
        return None, [], None

    logger.info(
        "Spectacle: MokkariService: Init lookup -> target_upc: '%s', original_barcode: '%s'",
        target_upc,
        original_barcode,
    )

    user = metron_user or os.getenv("METRON_USER") or os.getenv("MOKKARI_USER")
    password = metron_pass or os.getenv("METRON_PASS") or os.getenv("MOKKARI_PASS")

    if not user or not password:
        logger.error(
            "Spectacle: MokkariService: Mokkari credentials (metron_user/metron_pass) are missing!"
        )

        return None, [], None

    mokkari_cache = (
        SqliteCache(MOKKARI_CACHE_PATH, expire=3600) if SqliteCache else None
    )
    api = mokkari.api(user, password, cache=mokkari_cache)
    api.timeout = 10

    is_isbn = str(target_upc).startswith(("978", "979"))
    query_param = {"upc": target_upc, "page": 1}

    logger.info(
        "Spectacle: MokkariService: Executing issues_list query with params: %s (is_isbn: %s)",
        query_param,
        is_isbn,
    )

    start_time = time.time()
    issues = []
    try:
        # issues = api.issues_list(query_param)

        resp = requests.get(
            "https://metron.cloud/api/issue/",
            params=query_param,
            auth=(user, password),
            headers={"User-Agent": "Spectacle/1.0"},
            timeout=15,
        )
        if resp.status_code == 429:
            raise RuntimeError("Metron rate limit exceeded (429)")
        resp.raise_for_status()
        payload = resp.json()
        issues = payload.get("results", []) if isinstance(payload, dict) else []
        elapsed = time.time() - start_time

        logger.info(
            "Spectacle: MokkariService: Single-page query completed in %.2f seconds. Returned %s results (total count: %s).",
            elapsed,
            len(issues),
            payload.get("count") if isinstance(payload, dict) else "N/A",
        )
    except Exception as query_err:
        elapsed = time.time() - start_time

        logger.exception(
            "Spectacle: MokkariService: EXCEPTION during single-page issue lookup (%s) after %.2f seconds: %s",
            query_param,
            elapsed,
            query_err,
        )

        raise

    logger.debug(
        "Spectacle: MokkariService: Mokkari returned `issues` payload: %s",
        issues,
    )

    if not issues and not is_isbn and target_upc != original_barcode:
        logger.info(
            "Spectacle: MokkariService: target_upc miss for UPC, retrying with original barcode: %s",
            original_barcode,
        )

        start_retry = time.time()
        try:
            issues = api.issues_list({"upc": original_barcode})

            logger.info(
                "Spectacle: MokkariService: Retry issues_list completed in %.2f seconds. Results: %s",
                time.time() - start_retry,
                len(issues) if issues else 0,
            )
        except Exception as retry_err:
            logger.exception(
                "Spectacle: MokkariService: EXCEPTION during retry issues_list: %s",
                retry_err,
            )

    if not issues:
        logger.warning(
            "Spectacle: MokkariService: Lookup failed — zero issue records found for barcode %s (query_param: %s)",
            target_upc,
            query_param,
        )

        return None, [], None

    first_issue = issues[0]
    issue_id = get_val(first_issue, "id")

    if not issue_id:
        logger.warning(
            "Spectacle: MokkariService: First issue record is missing an 'id': %s",
            first_issue,
        )
        return None, [], None

    logger.info(
        "Spectacle: MokkariService: Found anchor issue ID %s, fetching detailed issue payload from Metron",
        issue_id,
    )

    time.sleep(0.5)

    start_detail = time.time()
    try:
        issue = api.issue(issue_id)

        logger.info(
            "Spectacle: MokkariService: api.issue(%s) fetched successfully in %.2f seconds",
            issue_id,
            time.time() - start_detail,
        )
    except Exception as detail_err:
        logger.exception(
            "Spectacle: MokkariService: EXCEPTION while fetching detail for issue ID %s: %s",
            issue_id,
            detail_err,
        )

        return None, [], None

    logger.debug(f"🔍 [Spectacle] detailed issue payload: {issue}")

    raw_mokkari_price = get_val(issue, "price")
    cleaned_mokkari_price = clean_price_string(raw_mokkari_price)

    store_date = get_val(issue, "store_date")
    issue_img = get_val(issue, "image")

    series_obj = get_val(issue, "series")
    pub_obj = get_val(series_obj, "publisher")

    full_anchor = {
        "id": get_val(issue, "id"),
        "series": {
            "id": get_val(series_obj, "id"),
            "name": get_val(series_obj, "name", "Unknown"),
            "volume": get_val(series_obj, "volume"),
            "publisher": {"name": get_val(pub_obj, "name", "Unknown")}
            if pub_obj
            else {},
        },
        "number": get_val(issue, "number"),
        "price": cleaned_mokkari_price,
        "store_date": store_date,
        "variant": get_val(issue, "variant", "") or get_val(issue, "cover", ""),
        "image": str(issue_img) if issue_img else "",
        "desc": get_val(issue, "desc", "") or get_val(issue, "description", ""),
    }

    raw_variants = get_val(issue, "variants", []) or []
    all_issue_variants = []

    for variant in raw_variants:
        variant_upc = str(get_val(variant, "upc") or get_val(variant, "sku") or "")
        clean_variant_upc = "".join(c for c in variant_upc if c.isdigit())
        variant_img = get_val(variant, "image")
        variant_price = clean_price_string(get_val(variant, "price"))

        all_issue_variants.append({
            "id": get_val(variant, "id"),
            "name": get_val(variant, "name", "") or get_val(variant, "variant", ""),
            "upc": clean_variant_upc,
            "price": variant_price,
            "image": str(variant_img) if variant_img else "",
        })

    logger.info(
        "Spectacle: MokkariService: Successfully parsed anchor ID %s with %s variants",
        issue_id,
        len(all_issue_variants),
    )

    return full_anchor, all_issue_variants, issue_id
