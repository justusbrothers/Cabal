import logging
import re
from datetime import datetime

from django.db.models import Sum
from part.models import Part
from stock.models import StockItem

from cabal.utils.listings import (
    get_listing_price,  # noqa: F401
    get_parameter_value,  # noqa: F401
    get_part_images,  # noqa: F401
    normalize_ipn,  # noqa: F401
)

from .utils import DOMAIN

logger = logging.getLogger("Syncroth")


def add_domain(path):
    if not path:
        return ""

    if path.startswith(("http://", "https://")):
        return path

    return f"{DOMAIN}/{path.lstrip('/')}"


def clean_description_text(text):
    if not text:
        return ""

    def date_tag_replacer(match):
        iso_date = match.group(1)
        formatted_date = format_date_str(iso_date)
        return f"[In Stock: {formatted_date}]"

    text = re.sub(
        r"\[In Stock:\s*(\d{4}-\d{2}-\d{2})\]",
        date_tag_replacer,
        text,
        flags=re.IGNORECASE,
    )

    def replacer(match):
        segment = match.group(0)
        if segment.isupper():
            return segment.lower().capitalize()
        return segment

    cleaned = re.sub(r"\b[A-Z]{2,}(?:\s+[A-Z0-9_]+)*\b", replacer, text)
    cleaned = re.sub(r"…\s+([a-z])", lambda m: f"… {m.group(1).upper()}", cleaned)

    return cleaned.strip()


def extract_all_components(component_item, visited=None):
    if visited is None:
        visited = set()

    comp_part = (
        component_item.part
        if hasattr(component_item, "part") and component_item.part is not None
        else component_item
    )

    # Guard against circular reference loops
    if comp_part.pk in visited:
        return []

    visited.add(comp_part.pk)

    # Check if this component has sub-components (like a nested pack)
    sub_pack_components = getattr(comp_part, "_pack_components", None)

    # CRITICAL: Prevent a pack from treating itself as a sub-component
    if sub_pack_components:
        sub_comps = []

        for sub in sub_pack_components:
            sub_part = (
                sub.part if hasattr(sub, "part") and sub.part is not None else sub
            )

            if sub_part.pk != comp_part.pk:  # Don't recurse on self!
                sub_comps.extend(extract_all_components(sub, visited))

        return sub_comps

    return [comp_part]


def format_date_str(date_str):
    try:
        dt = datetime.strptime(date_str, "%Y-%m-%d")
        formatted = dt.strftime("%B %d, %Y")

        return re.sub(r"\b0(\d,)", r"\1", formatted)
    except (ValueError, TypeError):
        return date_str


def get_actual_quantity(item):
    # 1. Prioritize explicit in-memory deduction overrides
    if hasattr(item, "_override_qty"):
        logger.info(
            f"[Syncroth:get_actual_quantity] Using _override_qty: {item._override_qty}"
        )
        return item._override_qty

    part_obj = getattr(item, "part", item)
    if hasattr(part_obj, "_override_qty"):
        logger.info(
            f"[Syncroth:get_actual_quantity] Using part._override_qty: {part_obj._override_qty}"
        )
        return part_obj._override_qty

    # 2. Check existing pack inheritance logic
    if hasattr(item, "_is_pack_inheritance"):
        qty = getattr(item, "_pack_qty", 1)
        logger.info(
            f"[Syncroth:get_actual_quantity] Using _pack_qty from pack inheritance: {qty}"
        )
        return qty

    # 3. Handle StockItem instances
    if isinstance(item, StockItem):
        qty = int(item.quantity)
        logger.info(f"[Syncroth:get_actual_quantity] Using StockItem quantity: {qty}")
        return qty

    # 4. Handle Part instances (DB aggregate fallback)
    if isinstance(item, Part):
        stock_total = StockItem.objects.filter(part=item).aggregate(
            total=Sum("quantity")
        )["total"]
        qty = int(stock_total) if stock_total else 0
        logger.info(
            f"[Syncroth:get_actual_quantity] Using DB aggregate quantity: {qty}"
        )
        return qty

    logger.info("[Syncroth:get_actual_quantity] Default return value: 1")
    return 1


def parse_pull_line_consumption(raw_line):
    line = raw_line.strip()
    if not line:
        return {}

    logger.info(f"[Syncroth:parse_pull_line_consumption] Processing line: '{line}'")

    qty_match = re.search(r"[xX\*](\d+)$", line)
    requested_qty = int(qty_match.group(1)) if qty_match else 1
    clean_entry = re.sub(r"[xX\*]\d+$", "", line).strip()
    upper_ipn = clean_entry.upper()

    logger.info(
        f"[Syncroth:parse_pull_line_consumption] clean_entry: '{clean_entry}', upper_ipn: '{upper_ipn}'"
    )

    consumption = {}

    pack_match = re.search(r"PACK", upper_ipn)
    if pack_match:
        logger.info("[Syncroth:parse_pull_line_consumption] Found PACK in upper_ipn")
        pack_match_form = re.search(r"[-]?(\d+)PACK", upper_ipn)
        if pack_match_form:
            pack_start = pack_match_form.start()
            num_before = pack_match_form.group(1)
            issues_per_pack = int(num_before)
            logger.info(
                f"[Syncroth:parse_pull_line_consumption] Explicit number found - num_before: {num_before}, issues_per_pack: {issues_per_pack}"
            )
        else:
            pack_start = upper_ipn.find("PACK")
            issues_per_pack = 1
            logger.info(
                "[Syncroth:parse_pull_line_consumption] No explicit number - issues_per_pack set to 1"
            )

        base_ipn = clean_entry[:pack_start].rstrip("-")
        after_pack = upper_ipn[pack_match.end() :].strip()
        cover_letters = [c for c in after_pack if c.isalpha() and c != "X"]
        logger.info(
            f"[Syncroth:parse_pull_line_consumption] base_ipn: '{base_ipn}', after_pack: '{after_pack}', cover_letters: {cover_letters}"
        )

        if not cover_letters:
            cover_letters = ["A"]

        for letter in cover_letters:
            target_ipn = base_ipn if letter == "A" else f"{base_ipn}{letter}"
            deduction = issues_per_pack * requested_qty
            logger.info(
                f"[Syncroth:parse_pull_line_consumption] Deducting {deduction} from {target_ipn}"
            )
            consumption[target_ipn] = consumption.get(target_ipn, 0) + deduction
    else:
        logger.info(
            "[Syncroth:parse_pull_line_consumption] No PACK found - treating as regular IPN"
        )
        consumption[clean_entry] = consumption.get(clean_entry, 0) + requested_qty

    logger.info(
        f"[Syncroth:parse_pull_line_consumption] Final consumption dict: {consumption}"
    )
    return consumption
