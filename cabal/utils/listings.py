# cabal/utils/listings.py
# Canonical listing-price / IPN helpers shared across the Cabal apps.

import logging

from django.contrib.contenttypes.models import ContentType

from cabal.utils.constants import DOMAIN
from cabal.utils.inventree_compat import Parameter

logger = logging.getLogger("inventree")


def add_domain(path):
    if not path:
        return ""

    if path.startswith(("http://", "https://")):
        return path

    return f"{DOMAIN}/{path.lstrip('/')}"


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
            f"Error getting parameter '{parameter_name}': {type(e).__name__}",
            exc_info=True,
        )
        return default


def get_part_images(part, ref, max_images=8):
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


def normalize_ipn(raw_ipn):
    if not raw_ipn:
        return ""
    ipn_str = str(raw_ipn)
    if ":" in ipn_str:
        ipn_str = ipn_str.split(":", 1)[1]
    return ipn_str.strip().upper()
