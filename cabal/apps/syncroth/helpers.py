import logging
import re

from django.contrib.contenttypes.models import ContentType
from django.db.models import Sum
from part.models import Part
from stock.models import StockItem

from .utils import DOMAIN

try:
    from common.models import Parameter
except ImportError:
    from part.models import Parameter

logger = logging.getLogger("Syncroth")
logger.propagate = False


def add_domain(path):
    if not path:
        return ""
    if path.startswith(("http://", "https://")):
        return path
    return f"{DOMAIN}/{path.lstrip('/')}"


def get_parameter_value(part, parameter_name, default=None):
    try:
        if hasattr(part, "parameters") and hasattr(part.parameters, "filter"):
            param = part.parameters.filter(
                template__name__iexact=parameter_name
            ).first()
            if param:
                return param.data

        part_pk = getattr(part, "pk", None)
        if not part_pk:
            return default

        content_type = ContentType.objects.get_for_model(part)
        parameter = Parameter.objects.filter(
            model_type=content_type,
            model_id=part_pk,
            template__name__iexact=parameter_name,
        ).first()

        if parameter:
            return parameter.data

        return default
    except Exception as e:
        logger.warning(
            f"Error getting parameter '{parameter_name}': {type(e).__name__}"
        )
        return default


def get_listing_price(part, override_param_names=None):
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

    if override_param_names:
        for param_name in override_param_names:
            val = get_parameter_value(part, param_name)
            if val is not None and str(val).strip() != "":
                try:
                    clean_val = str(val).replace("$", "").replace(",", "").strip()
                    return float(clean_val)
                except (ValueError, TypeError):
                    continue

    return None


def get_actual_quantity(item):
    # 1. Prioritize explicit in-memory deduction overrides
    if hasattr(item, "_override_qty"):
        return item._override_qty

    part_obj = getattr(item, "part", item)
    if hasattr(part_obj, "_override_qty"):
        return part_obj._override_qty

    # 2. Check existing pack inheritance logic
    if hasattr(item, "_is_pack_inheritance"):
        return getattr(item, "_pack_qty", 1)

    # 3. Handle StockItem instances
    if isinstance(item, StockItem):
        return int(item.quantity)

    # 4. Handle Part instances (DB aggregate fallback)
    if isinstance(item, Part):
        stock_total = StockItem.objects.filter(part=item).aggregate(
            total=Sum("quantity")
        )["total"]
        return int(stock_total) if stock_total else 0

    return 1


def get_part_images(part, max_images=8):
    images = []
    if hasattr(part, "attachments"):
        for attachment in part.attachments.all():
            fn = attachment.attachment.name.lower()
            if fn.endswith((".jpg", ".jpeg", ".png", ".webp", ".gif")):
                images.append(add_domain(attachment.attachment.url))
    if (
        part.image
        and hasattr(part.image, "url")
        and "placeholder" not in part.image.url.lower()
    ):
        images.append(add_domain(part.image.url))
    seen, final = set(), []
    for img in images:
        if img not in seen:
            seen.add(img)
            final.append(img)
        if len(final) >= max_images:
            break
    return final


def parse_pull_line_consumption(raw_line):
    line = raw_line.strip()
    if not line:
        return {}

    qty_match = re.search(r"[xX\*](\d+)$", line)
    requested_qty = int(qty_match.group(1)) if qty_match else 1
    clean_entry = re.sub(r"[xX\*]\d+$", "", line).strip()
    upper_ipn = clean_entry.upper()

    consumption = {}

    pack_match = re.search(r"PACK", upper_ipn)
    if pack_match:
        pack_match_form = re.search(r"[-]?(\d+)PACK", upper_ipn)
        if pack_match_form:
            pack_start = pack_match_form.start()
            num_before = pack_match_form.group(1)
            issues_per_pack = int(num_before)
        else:
            pack_start = upper_ipn.find("PACK")
            issues_per_pack = 1

        base_ipn = clean_entry[:pack_start].rstrip("-")
        after_pack = upper_ipn[pack_match.end() :].strip()
        cover_letters = [c for c in after_pack if c.isalpha() and c != "X"]

        if not cover_letters:
            cover_letters = ["A"]

        for letter in cover_letters:
            target_ipn = base_ipn if letter == "A" else f"{base_ipn}{letter}"
            deduction = issues_per_pack * requested_qty
            consumption[target_ipn] = consumption.get(target_ipn, 0) + deduction
    else:
        consumption[clean_entry] = consumption.get(clean_entry, 0) + requested_qty

    return consumption
