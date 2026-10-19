# /plugins/Cabal/cabal/utils/comics.py

import logging
import re

from django.db.models import Q
from part.models import Part

try:
    from common.models import Parameter
except ImportError:
    try:
        from part.models import Parameter
    except ImportError:
        Parameter = None

logger = logging.getLogger("inventree")


def extract_title_and_cover(raw_title: str) -> tuple[str, str | None]:
    """
    Splits a title into base issue name and cover designation, stripping out
    dashes, colons, and artist details.
    """
    clean = raw_title.strip()

    match = re.search(r"^(.*?)(?:[\s\-:]+)(Cover\s+[A-Za-z0-9]+)", clean, re.IGNORECASE)
    if match:
        base_title = match.group(1).strip()
        cover_deg = match.group(2).strip()
        return base_title, cover_deg

    return clean, None


def get_listing_price(part, override_param_names=None):
    """
    Retrieves the listing / sale price for a part using InvenTree's native
    get_price() method or dictionary fallbacks.
    """
    native_price = None

    if hasattr(part, "get_price") and callable(part.get_price):
        native_price = part.get_price(1)
    elif isinstance(part, dict):
        native_price = (
            part.get("sale_price") or part.get("price") or part.get("pricing_min")
        )

    if native_price is not None and str(native_price).strip() != "":
        try:
            clean_price = str(native_price).replace("$", "").replace(",", "").strip()
            price_float = float(clean_price)
            if price_float > 0:
                return price_float
        except (ValueError, TypeError):
            pass

    return 0.00


def lookup_ipns_by_comic_names(comic_names: list[str]) -> list[dict]:
    """
    Scans InvenTree parts against a list of comic titles/names.
    Handles punctuation differences like dashes, colons, and extra variant text.
    Includes comprehensive debugging outputs.
    """
    if not isinstance(comic_names, list) or not comic_names:
        logger.debug(
            "[Cabal Comics] lookup_ipns_by_comic_names received empty input list."
        )
        return []

    results = []
    seen_part_ids = set()

    logger.debug(
        f"[Cabal Comics] Starting lookup for {len(comic_names)} input comic name(s)."
    )

    for index, name in enumerate(comic_names, start=1):
        raw_name = str(name).strip()
        if not raw_name:
            logger.debug(f"[Cabal Comics] Item #{index}: Skipping empty line/name.")
            continue

        base_title, cover_designation = extract_title_and_cover(raw_name)
        logger.debug(
            f"[Cabal Comics] Item #{index} [{raw_name}] -> Base: '{base_title}' | Cover: '{cover_designation}'"
        )

        if cover_designation:
            parts = Part.objects.filter(
                Q(name__icontains=base_title) & Q(name__icontains=cover_designation)
            )
            logger.debug(
                f"[Cabal Comics] Query type: Cover Match. Found {parts.count()} part(s)."
            )
        else:
            parts = Part.objects.filter(name__iexact=base_title)

            if not parts.exists():
                logger.debug(
                    f"[Cabal Comics] Exact match for '{base_title}' failed. Trying Cover A / fallback filters..."
                )
                parts = Part.objects.filter(
                    Q(name__iexact=f"{base_title} Cover A")
                    | Q(name__iexact=f"{base_title} - Cover A")
                    | Q(name__icontains=base_title)
                ).exclude(
                    Q(name__icontains="Cover B")
                    | Q(name__icontains="Cover C")
                    | Q(name__icontains="Cover D")
                    | Q(name__icontains="Cover E")
                    | Q(name__icontains="Variant")
                )

                if not parts.exists():
                    logger.debug(
                        f"[Cabal Comics] Filtered fallback failed. Broadening to icontains for '{base_title}'..."
                    )
                    parts = Part.objects.filter(name__icontains=base_title)

            logger.debug(
                f"[Cabal Comics] Final query match count for '{raw_name}': {parts.count()} part(s)."
            )

        matched_for_this_name = 0
        for part in parts:
            if part.pk in seen_part_ids:
                logger.debug(
                    f"[Cabal Comics] -> Part ID {part.pk} ({part.name}) skipped (already processed)."
                )
                continue
            seen_part_ids.add(part.pk)

            # Safely extract IPN from model attributes/properties
            ipn_val = getattr(part, "IPN", None) or getattr(part, "ipn", None)
            if ipn_val is not None:
                ipn_val = str(ipn_val).strip()

            if not ipn_val and Parameter is not None:
                try:
                    param = Parameter.objects.filter(
                        part=part, template__name__icontains="IPN"
                    ).first()
                    if param and param.data:
                        ipn_val = str(param.data).strip()
                        logger.debug(
                            f"[Cabal Comics] -> Resolved IPN '{ipn_val}' from Parameter table for part ID {part.pk}."
                        )
                except Exception as e:
                    logger.debug(
                        f"[Cabal Comics] -> Error querying Parameter model for part ID {part.pk}: {e}"
                    )

            resolved_ipn = ipn_val if ipn_val else "NO_IPN_ASSIGNED"
            if resolved_ipn == "NO_IPN_ASSIGNED":
                logger.warning(
                    f"[Cabal Comics] ⚠️ NO_IPN_ASSIGNED for matched part: ID {part.pk} ('{part.name}')"
                )

            sale_price = get_listing_price(part)

            results.append({
                "id": part.pk,
                "name": part.name,
                "ipn": resolved_ipn,
                "description": getattr(part, "description", ""),
                "sale_price": sale_price,
            })
            matched_for_this_name += 1

        if matched_for_this_name == 0:
            logger.warning(
                f"[Cabal Comics] ❌ Failed to find any matching InvenTree parts for input query: '{raw_name}'"
            )

    logger.debug(
        f"[Cabal Comics] Lookup complete. Total unique parts matched: {len(results)}."
    )
    return results


def get_ipn_for_comic_title(title: str, cache_dict: dict = None) -> str:
    """
    Helper function to perform a fast IPN lookup for a single comic title,
    with optional dictionary caching to eliminate duplicate database queries.
    """
    if not title:
        return "NO_IPN_ASSIGNED"

    if cache_dict is not None and title in cache_dict:
        logger.debug(
            f"[Cabal Comics Cache] Cache hit for title: '{title}' -> IPN: '{cache_dict[title]}'"
        )
        return cache_dict[title]

    matches = lookup_ipns_by_comic_names([title])
    ipn_res = matches[0]["ipn"] if matches else "NO_IPN_ASSIGNED"

    if cache_dict is not None:
        cache_dict[title] = ipn_res
        logger.debug(
            f"[Cabal Comics Cache] Cache store for title: '{title}' -> IPN: '{ipn_res}'"
        )

    return ipn_res
