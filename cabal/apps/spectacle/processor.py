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


def _find_matching_variant(all_issue_variants: list, original_barcode: str):
    """Find the variant whose UPC matches the scanned barcode, if any."""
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

    return matched_variant


def _resolve_publisher_code(raw_publisher_name: str, original_barcode: str) -> str:
    """Resolve a publisher code by name lookup, normalization, or barcode prefix."""
    pub_code = constants.PUBLISHER_CODES.get(raw_publisher_name, "UNK")
    if pub_code == "UNK":
        normalized_name = normalize_publisher_name(raw_publisher_name)
        # Guard against empty names: "" is contained in every string and
        # would wrongly match the first registry entry.
        if normalized_name:
            for known_name, code in constants.PUBLISHER_CODES.items():
                known_normalized = normalize_publisher_name(known_name)
                if not known_normalized:
                    continue
                # Bidirectional containment so Google Books imprint variants
                # still match (e.g. "Mad Cave Studios" vs registry
                # "Mad Cave Comics", "Marvel Worldwide, Inc." vs "Marvel").
                if (
                    normalized_name in known_normalized
                    or known_normalized in normalized_name
                ):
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

    if pub_code == "UNK" and original_barcode.startswith(("978", "979")):
        # ISBN fallback for trades: Google Books publisher data is sometimes
        # missing or outright wrong, but the ISBN registration element is stable.
        for prefix in sorted(
            constants.PUBLISHER_ISBN_PREFIXES.keys(), key=len, reverse=True
        ):
            if original_barcode.startswith(prefix):
                pub_code = constants.PUBLISHER_ISBN_PREFIXES[prefix]
                logger.debug(
                    "Spectacle: Resolved publisher code via ISBN prefix '%s' -> %s",
                    prefix,
                    pub_code,
                )

                break

    return pub_code


def _resolve_title_and_variant(
    is_cover_a: bool,
    is_trade: bool,
    series_name: str,
    issue_number,
    volume,
    raw_variant_name: str,
    scanned_v_char: str,
):
    """Resolve the variant label and display title for the scanned issue."""
    if is_cover_a and not is_trade:
        logger.info("Spectacle.processor.process_comic_issue_data -> COVER A")

        variant_label = "Standard"

        display_title = f"{series_name} #{issue_number}"
    elif is_trade:
        logger.info("Spectacle.processor.process_comic_issue_data -> TRADE")

        variant_label = "Trade"

        # 1. Remove "Volume <number>" case-insensitively
        cleaned_title = re.sub(r"\b[Vv]olume\s+\d+\b", "", series_name)

        # 2. Fix punctuation: turn ", :" into ":" and " :" into ":"
        cleaned_title = re.sub(r",\s*:", ":", cleaned_title)
        cleaned_title = re.sub(r"\s+:", ":", cleaned_title)

        # 3. Ensure proper spacing after colons if missing (e.g., "Word:Word" -> "Word: Word")
        cleaned_title = re.sub(r":(?=\S)", ": ", cleaned_title)

        # 4. Clean up any leftover trailing hyphens and extra spaces
        cleaned_title = re.sub(
            r"\s*-\s*$", "", cleaned_title.strip()
        )  # removes trailing hyphen
        cleaned_title = re.sub(r"\s+", " ", cleaned_title)  # collapses multiple spaces

        series_name = cleaned_title

        display_title = f"{cleaned_title} - Volume {volume} TPB"
        issue_number = volume
    else:
        logger.info("Spectacle.processor.process_comic_issue_data -> VARIANT")

        variant_label = raw_variant_name
        logger.info(
            "Spectacle.processor.process_comic_issue_data -> variant_label: %s",
            variant_label,
        )

        cover_prefix = (
            f"Cover {scanned_v_char} "
            if not re.search(r"\bcover\b", raw_variant_name, re.I)
            else ""
        )
        logger.info(
            "Spectacle.processor.process_comic_issue_data -> cover_prefix: %s",
            cover_prefix,
        )

        display_title = (
            f"{series_name} #{issue_number} - {cover_prefix}{raw_variant_name}"
        )
        logger.info(
            "Spectacle.processor.process_comic_issue_data -> display_title: %s",
            display_title,
        )

    return variant_label, series_name, issue_number, display_title


def _build_comic_data(
    display_title: str,
    scanned_ipn: str,
    series_name: str,
    issue_number,
    volume,
    raw_publisher_name: str,
    category,
    pub_code: str,
    variant_label,
    clean_description: str,
    scanned_metron_id,
    scanned_image,
    scanned_price: str,
    floated_price: str,
    store_date_str: str,
    original_barcode: str,
) -> dict:
    """Assemble the formatted comic_data payload."""
    return {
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
        "metron_url": f"https://metron.cloud/issue/{scanned_metron_id}/"
        if scanned_metron_id and str(scanned_metron_id).isdigit()
        else None,
        "metron_id": int(scanned_metron_id)
        if scanned_metron_id and str(scanned_metron_id).isdigit()
        else None,
        "image_url": str(scanned_image),
        "part_link": f"https://metron.cloud/issue/{scanned_metron_id}/"
        if scanned_metron_id and str(scanned_metron_id).isdigit()
        else None,
        "listed_on_whatnot": True,
        "price": scanned_price,
        "floated_price": floated_price,
        "store_date": store_date_str,
        "upc": original_barcode,
    }


def _build_cover_a_entry(
    full_anchor: dict,
    series_name: str,
    issue_number,
    pub_code: str,
    base_ipn_slug: str,
    volume,
    is_trade: bool,
    clean_description: str,
    standard_barcode: str,
    original_barcode: str,
    matched_variant,
) -> dict:
    """Build the Cover A entry that always leads the variants list."""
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
    cover_a_ipn = build_ipn(pub_code, base_ipn_slug, issue_number, volume, "", is_trade)
    raw_anchor_id = full_anchor.get("id")
    cover_a_metron_id = (
        int(raw_anchor_id)
        if raw_anchor_id and str(raw_anchor_id).isdigit()
        else raw_anchor_id
    )

    cover_a_is_match = (original_barcode == standard_barcode) or (not matched_variant)

    return {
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


def _build_variants_list(
    all_issue_variants: list,
    standard_barcode: str,
    original_barcode: str,
    series_name: str,
    issue_number,
    pub_code: str,
    base_ipn_slug: str,
    volume,
    is_trade: bool,
    clean_description: str,
    full_anchor: dict,
    cover_a_entry: dict,
) -> list:
    """Append every non-Cover-A variant from the issue to the variants list."""
    cover_a_metron_id = cover_a_entry["metron_id"]
    cover_a_price = cover_a_entry["price"]

    variants_list = [cover_a_entry]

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
        v_ipn = build_ipn(
            pub_code, base_ipn_slug, issue_number, volume, v_char, is_trade
        )

        v_price = variant.get("price") or cover_a_price
        v_fl_price = safe_ceil_price(v_price)

        variants_list.append(
            {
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
            }
        )

    return variants_list


def process_comic_issue_data(
    full_anchor: dict,
    all_issue_variants: list,
    original_barcode: str,
    standard_barcode: str,
    is_trade: bool,
) -> tuple[dict, list]:
    """
    Processes raw issue and variant payloads into formatted comic data and variant lists.
    """
    logger.info(
        "Spectacle.processor.process_comic_issue_data -> full_anchor: %s", full_anchor
    )
    logger.info(
        "Spectacle.processor.process_comic_issue_data -> all_issue_variants: %s",
        all_issue_variants,
    )
    logger.info(
        "Spectacle.processor.process_comic_issue_data -> original_barcode: %s",
        original_barcode,
    )
    logger.info(
        "Spectacle.processor.process_comic_issue_data -> standard_barcode: %s",
        standard_barcode,
    )
    logger.info(
        "Spectacle.processor.process_comic_issue_data -> is_trade: %s", is_trade
    )

    matched_variant = _find_matching_variant(all_issue_variants, original_barcode)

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
    pub_code = _resolve_publisher_code(raw_publisher_name, original_barcode)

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

    logger.info(
        "Spectacle.processor.process_comic_issue_data -> scanned_image: %s",
        scanned_image,
    )
    logger.info(
        "Spectacle.processor.process_comic_issue_data -> scanned_price: %s",
        scanned_price,
    )

    scanned_v_char = extract_variant_char(raw_variant_name, upc=original_barcode)
    logger.info(
        "Spectacle.processor.process_comic_issue_data -> scanned_v_char: %s",
        scanned_v_char,
    )

    is_cover_a = not scanned_v_char
    logger.info(
        "Spectacle.processor.process_comic_issue_data -> is_cover_a: %s", is_cover_a
    )

    (
        variant_label,
        series_name,
        issue_number,
        display_title,
    ) = _resolve_title_and_variant(
        is_cover_a,
        is_trade,
        series_name,
        issue_number,
        volume,
        raw_variant_name,
        scanned_v_char,
    )

    scanned_ipn = build_ipn(
        pub_code, base_ipn_slug, issue_number, volume, scanned_v_char, is_trade
    )
    logger.info(
        "Spectacle.processor.process_comic_issue_data -> scanned_ipn: %s", scanned_ipn
    )

    floated_price = safe_ceil_price(scanned_price)

    comic_data = _build_comic_data(
        display_title,
        scanned_ipn,
        series_name,
        issue_number,
        volume,
        raw_publisher_name,
        category,
        pub_code,
        variant_label,
        clean_description,
        scanned_metron_id,
        scanned_image,
        scanned_price,
        floated_price,
        store_date_str,
        original_barcode,
    )

    cover_a_entry = _build_cover_a_entry(
        full_anchor,
        series_name,
        issue_number,
        pub_code,
        base_ipn_slug,
        volume,
        is_trade,
        clean_description,
        standard_barcode,
        original_barcode,
        matched_variant,
    )

    variants_list = _build_variants_list(
        all_issue_variants,
        standard_barcode,
        original_barcode,
        series_name,
        issue_number,
        pub_code,
        base_ipn_slug,
        volume,
        is_trade,
        clean_description,
        full_anchor,
        cover_a_entry,
    )

    return comic_data, variants_list
