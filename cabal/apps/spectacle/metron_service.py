# /plugins/Cabal/cabal/apps/spectacle/metron_service.py

import logging
import os
import time

import requests

from .services import clean_price_string

logger = logging.getLogger("Spectacle")


def fetch_issue_via_direct_rest(target_upc: str):
    """
    Retrieves Metron credentials, sets up basic auth headers, and queries
    the direct Metron REST API using the target UPC.

    Returns:
        (full_anchor, all_issue_variants, issue_id) or (None, [], None) if failed.
    """
    metron_user = os.environ.get("METRON_USER")
    metron_pass = os.environ.get("METRON_PASS")

    if not metron_user or not metron_pass:
        logger.error(
            "Spectacle: MetronService: Environment variables METRON_USER or METRON_PASS are missing!"
        )
        raise ValueError("Metron credentials missing")

    headers = {
        "Accept": "application/json",
        "User-Agent": "InvenTree-Spectacle/1.0 (info@justusbrothers.shop; custom plugin)",
    }
    auth = requests.auth.HTTPBasicAuth(metron_user, metron_pass)

    logger.info("Spectacle: MetronService: Direct API fallback for UPC: %s", target_upc)

    resp = requests.get(
        "https://metron.cloud/api/issue/",
        params={"upc": target_upc},
        auth=auth,
        headers=headers,
        timeout=15,
    )

    if resp.status_code != 200:
        logger.warning(
            "Spectacle: MetronService: List REST fetch failed with status code %s",
            resp.status_code,
        )
        return None, [], None

    results = resp.json().get("results", [])
    if not results:
        return None, [], None

    issue_id = results[0].get("id")
    logger.debug(
        "Spectacle: MetronService: Direct REST found issue ID %s, requesting details",
        issue_id,
    )
    time.sleep(0.5)

    detail_resp = requests.get(
        f"https://metron.cloud/api/issue/{issue_id}/",
        auth=auth,
        headers=headers,
        timeout=15,
    )

    if detail_resp.status_code != 200:
        logger.warning(
            "Spectacle: MetronService: Detail REST fetch failed with status code %s",
            detail_resp.status_code,
        )
        return None, [], None

    full_anchor = detail_resp.json()
    raw_variants = full_anchor.get("variants", []) or []
    all_issue_variants = []

    for variant in raw_variants:
        if isinstance(variant, dict):
            variant_upc = str(variant.get("upc") or variant.get("sku") or "")
            clean_variant_upc = "".join(c for c in variant_upc if c.isdigit())

            all_issue_variants.append({
                "id": variant.get("id"),
                "image": str(variant.get("image") or ""),
                "name": variant.get("name") or variant.get("variant") or "",
                "price": clean_price_string(variant.get("price")),
                "upc": clean_variant_upc,
            })

    logger.debug(
        "Spectacle: MetronService: Direct REST loaded anchor ID %s with %s variants",
        issue_id,
        len(all_issue_variants),
    )

    return full_anchor, all_issue_variants, issue_id
