# /plugins/Cabal/cabal/apps/spectacle/processor.py

import logging
import re
import textwrap

from cabal.utils import clean_text

from ... import constants
from .services import (
    build_ipn,
    clean_price_string,
    clean_text_encoding,
    extract_variant_char,
    normalize_publisher_name,
    safe_ceil_price,
    shorten_series_name,
    strip_html,
)

logger = logging.getLogger("Spectacle")


def process_comic_issue_data(
    full_anchor: dict,
    all_issue_variants: list,
    original_barcode: str,
    standard_barcode: str,
) -> tuple[dict, list]:
    """
    Processes raw issue and variant payloads into formatted comic data and variant lists.
    """
    matched_variant = None
    for var in all_issue_variants:
        if var.get("upc") == original_barcode:
            matched_variant = var
            logger.debug(
                "Spectacle: Matched variant in list by UPC: %s (Variant ID: %s)",
                original_barcode,
                var.get("id"),
            )
            break

    series_dict = full_anchor.get("series", {})
    series_name = clean_text(series_dict.get("name", "").strip())
    volume = series_dict.get("volume")
    issue_number = full_anchor.get("number", "?")

    raw_store_date = full_anchor.get("store_date")
    store_date_str = str(raw_store_date) if raw_store_date else ""

    publisher_dict = series_dict.get("publisher", {})
    raw_publisher_name = clean_text_encoding(
        publisher_dict.get("name", "Unknown Publisher")
    )
    normalized_name = normalize_publisher_name(raw_publisher_name)

    pub_code = constants.PUBLISHER_CODES.get(raw_publisher_name, "UNK")
    if pub_code == "UNK":
        for known_name, code in constants.PUBLISHER_CODES.items():
            if normalized_name in normalize_publisher_name(known_name):
                pub_code = code
                logger.debug(
                    "Spectacle: Resolved publisher code via normalization map: '%s' -> %s",
                    raw_publisher_name,
                    pub_code,
                )
                break

    if pub_code == "UNK" and len(original_barcode) >= 6:
        for prefix in sorted(
            constants.PUBLISHER_UPC_PREFIXES.keys(), key=len, reverse=True
        ):
            if original_barcode.startswith(prefix):
                pub_code = constants.PUBLISHER_UPC_PREFIXES[prefix]
                logger.debug(
                    "Spectacle: Resolved publisher code via UPC prefix '%s' -> %s",
                    prefix,
                    pub_code,
                )
                break

    category = constants.PUBLISHER_PART_CATEGORIES.get(pub_code, 1)
    base_ipn_slug = shorten_series_name(series_name)

    raw_desc = strip_html(full_anchor.get("desc") or full_anchor.get("description", ""))
    clean_description = textwrap.shorten(raw_desc, width=250, placeholder="...")

    if matched_variant:
        raw_variant_name = clean_text_encoding(matched_variant.get("name", ""))
        scanned_image = matched_variant.get("image") or str(
            full_anchor.get("image", "")
        )
        scanned_metron_id = matched_variant.get("id") or full_anchor.get("id")
        scanned_price = clean_price_string(
            matched_variant.get("price") or full_anchor.get("price")
        )
    else:
        raw_variant_name = clean_text_encoding(
            full_anchor.get("variant") or full_anchor.get("cover") or ""
        ).strip()
        scanned_image = str(full_anchor.get("image", ""))
        scanned_metron_id = full_anchor.get("id")
        scanned_price = clean_price_string(full_anchor.get("price"))

    scanned_v_char = extract_variant_char(raw_variant_name, upc=original_barcode)
    is_cover_a = not scanned_v_char

    if is_cover_a:
        variant_label = "Standard"
        display_title = f"{series_name} #{issue_number}"
    else:
        variant_label = raw_variant_name
        cover_prefix = (
            f"Cover {scanned_v_char} "
            if not re.search(r"\bcover\b", raw_variant_name, re.I)
            else ""
        )
        display_title = (
            f"{series_name} #{issue_number} - {cover_prefix}{raw_variant_name}"
        )

    scanned_ipn = build_ipn(
        pub_code, base_ipn_slug, issue_number, volume, scanned_v_char
    )
    floated_price = safe_ceil_price(scanned_price)

    comic_data = {
        "title": display_title,
        "ipn_proposed": scanned_ipn,
        "series": series_name,
        "issue": str(issue_number),
        "volume": str(volume) if volume else None,
        "publisher": raw_publisher_name,
        "category": category,
        "pub_code": pub_code,
        "variant": variant_label,
        "description": clean_description,
        "metron_url": f"https://metron.cloud/issue/{scanned_metron_id}/",
        "metron_id": int(scanned_metron_id),
        "image_url": str(scanned_image),
        "part_link": f"https://metron.cloud/issue/{scanned_metron_id}/",
        "listed_on_whatnot": True,
        "price": scanned_price,
        "floated_price": floated_price,
        "store_date": store_date_str,
        "upc": original_barcode,
    }

    cover_a_price = clean_price_string(full_anchor.get("price"))
    cover_a_fl_price = safe_ceil_price(cover_a_price)

    cover_a_raw_var = clean_text_encoding(
        full_anchor.get("variant") or full_anchor.get("cover") or ""
    ).strip()
    cover_a_label = (
        cover_a_raw_var
        if cover_a_raw_var and cover_a_raw_var.lower() not in ["none", "a", "cover a"]
        else "Standard"
    )
    cover_a_display = f"{series_name} #{issue_number}"
    cover_a_ipn = build_ipn(pub_code, base_ipn_slug, issue_number, volume, "")
    cover_a_metron_id = int(full_anchor.get("id"))

    cover_a_is_match = (original_barcode == standard_barcode) or (not matched_variant)

    variants_list = [
        {
            "metron_id": cover_a_metron_id,
            "variant": cover_a_label,
            "display_name": cover_a_display,
            "ipn_proposed": cover_a_ipn,
            "image_url": str(full_anchor.get("image", "")),
            "description": clean_description,
            "upc": standard_barcode,
            "price": cover_a_price,
            "floated_price": cover_a_fl_price,
            "is_scanned_match": cover_a_is_match,
        }
    ]

    for idx, variant in enumerate(all_issue_variants, start=1):
        variant_upc = variant.get("upc", "")

        if variant_upc == standard_barcode or variant.get("id") == cover_a_metron_id:
            continue

        raw_var_name = clean_text_encoding(variant.get("name", "")).strip()
        v_char = extract_variant_char(raw_var_name, upc=variant_upc, fallback_idx=idx)

        v_label = raw_var_name if raw_var_name else f"Variant {v_char}"
        v_cover_prefix = (
            f"Cover {v_char} "
            if v_char and not re.search(r"\bcover\b", raw_var_name, re.I)
            else ""
        )
        v_display = (
            f"{series_name} #{issue_number} - {v_cover_prefix}{raw_var_name}".strip(
                " -"
            )
        )
        v_ipn = build_ipn(pub_code, base_ipn_slug, issue_number, volume, v_char)

        v_price = variant.get("price") or cover_a_price
        v_fl_price = safe_ceil_price(v_price)

        variants_list.append({
            "metron_id": variant.get("id") or cover_a_metron_id,
            "variant": v_label,
            "display_name": v_display,
            "ipn_proposed": v_ipn,
            "image_url": variant.get("image") or str(full_anchor.get("image", "")),
            "description": clean_description,
            "upc": variant_upc,
            "price": v_price,
            "floated_price": v_fl_price,
            "is_scanned_match": (variant_upc == original_barcode),
        })

    return comic_data, variants_list
