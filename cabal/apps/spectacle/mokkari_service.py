# /plugins/Cabal/cabal/apps/mokkari_service.py

import logging
import os
import time

from .services import clean_price_string, get_val

logger = logging.getLogger("Spectacle")

try:
    import mokkari

    MOKKARI_AVAILABLE = True
    logger.info("Spectacle: MokkariService: Mokkari integrated successfully")
except ImportError:
    MOKKARI_AVAILABLE = False
    logger.info(
        "Spectacle: MokkariService: Mokkari library absent, applying direct fallback calls"
    )


def fetch_issue_via_mokkari(
    target_upc: str,
    original_barcode: str,
    metron_user: str = None,
    metron_pass: str = None,
):
    """
    Attempts to fetch issue data and variants using the Mokkari wrapper library.
    Falls back to environment variables or plugin settings if credentials are not passed.
    """
    if not MOKKARI_AVAILABLE:
        return None, [], None

    # Fallback to environment variables if parameters are omitted
    user = metron_user or os.getenv("METRON_USER") or os.getenv("MOKKARI_USER")
    password = metron_pass or os.getenv("METRON_PASS") or os.getenv("MOKKARI_PASS")

    if not user or not password:
        logger.error(
            "Spectacle: MokkariService: Mokkari credentials (metron_user/metron_pass) are missing!"
        )

        return None, [], None

    logger.debug(
        "Spectacle: MokkariService: Querying via Mokkari API wrapper for UPC: %s",
        target_upc,
    )

    api = mokkari.api(user, password)
    issues = api.issues_list({"upc": target_upc})

    if not issues and target_upc != original_barcode:
        logger.debug(
            "Spectacle: MokkariService: Mokkari target_upc miss, retrying with original barcode: %s",
            original_barcode,
        )

        issues = api.issues_list({"upc": original_barcode})

    if not issues:
        logger.exception("Mokkari lookup failed, `issues` not found")

        return None, [], None

    first_issue = issues[0]
    issue_id = get_val(first_issue, "id")

    if not issue_id:
        logger.exception("Mokkari lookup failed, `issue_id` not found")

        return None, [], None

    logger.debug(
        "Spectacle: MokkariService: Mokkari found issue ID %s, fetching detailed payload",
        issue_id,
    )
    time.sleep(0.5)

    issue = api.issue(issue_id)
    logger.info(f"🔍 [Spectacle] issue: {issue}")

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

    logger.debug(
        "Spectacle: MokkariService: Mokkari successfully parsed anchor ID %s with %s variants",
        issue_id,
        len(all_issue_variants),
    )

    return full_anchor, all_issue_variants, issue_id
