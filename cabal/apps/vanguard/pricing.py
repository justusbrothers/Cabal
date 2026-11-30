# /plugins/Cabal/cabal/apps/vanguard/pricing.py

import json
import logging
import re

from part.models import Part

from cabal.utils.inventree_compat import Parameter

from .listings import ListingsMixin

logger = logging.getLogger("Vanguard")

try:
    from part.models import Part
except ImportError:
    try:
        from InvenTree.models import Part
    except ImportError:
        Part = None


class PricingMixin:
    """Pricing methods (split from VanguardParser)."""

    @staticmethod
    def get_book_price(ipn):
        """
        Retrieves the price of a book/part based on its IPN.
        Checks InvenTree part attributes, pricing fields, or related parameters.
        Returns a float representing the price.
        """
        clean_ipn = ipn.strip() if ipn else ""

        if not clean_ipn or Part is None:
            return 0.00

        part = ListingsMixin.get_inventree_part_obj(clean_ipn)
        if not part:
            return 0.00

        # 1. Check InvenTree Sale Price breaks via Django's app registry
        try:
            from django.apps import apps

            PartSellPriceBreak = apps.get_model("part", "PartSellPriceBreak")

            if PartSellPriceBreak:
                sale_prices = PartSellPriceBreak.objects.filter(part=part.pk)

                for sp in sale_prices:
                    val = getattr(sp, "price", None)
                    if val is not None:
                        if hasattr(val, "amount"):
                            val = val.amount

                        return float(val)
        except Exception as e:
            logger.debug(
                f"🔍 [VanguardParser:get_book_price] step 1 lookup failed: {e}"
            )
            pass

        # 2. Check Part Parameters if Parameter model is available
        if Parameter is not None:
            try:
                params = Parameter.objects.filter(model_id=part.pk)

                for param in params:
                    template_name = ""

                    if hasattr(param, "template") and param.template:
                        template_name = str(getattr(param.template, "name", "")).lower()

                    data_str = str(getattr(param, "data", "")).lower()

                    if any(
                        term in template_name
                        for term in ["price", "retail", "cost", "msrp"]
                    ):
                        match = re.search(r"(\d+(?:\.\d+)?)", data_str)

                        if match:
                            return float(match.group(1))
            except Exception:
                pass

        # Default fallback comic price if none found
        return 0.00


    @staticmethod
    def calculate_sub_totals(sub_pulls_raw):
        breakdown = {}
        customer_totals = {}
        grand_total = 0.0

        if not sub_pulls_raw:
            return {"breakdown": {}, "customer_totals": {}, "grand_total": 0.0}

        if isinstance(sub_pulls_raw, str):
            stripped = sub_pulls_raw.strip()
            if stripped.startswith("[") or stripped.startswith("{"):
                try:
                    sub_pulls_raw = json.loads(sub_pulls_raw)
                except (json.JSONDecodeError, TypeError):
                    sub_pulls_raw = stripped.splitlines()
            else:
                sub_pulls_raw = stripped.splitlines()

        if isinstance(sub_pulls_raw, dict):
            sub_pulls_raw = (
                sub_pulls_raw.get("pulls")
                or sub_pulls_raw.get("data")
                or [sub_pulls_raw]
            )

        if not isinstance(sub_pulls_raw, (list, tuple)):
            sub_pulls_raw = []

        for item in sub_pulls_raw:
            if isinstance(item, str):
                item = item.strip()
                if not item:
                    continue

                if ":" in item:
                    parts = item.split(":", 1)
                    customer_name = parts[0].strip().title()
                    ipn_val = parts[1].strip()
                else:
                    customer_name = "Unknown"
                    ipn_val = item

                title_val = ListingsMixin.get_inventree_part_name(ipn_val)
                retail_val = PricingMixin.get_book_price(ipn_val)

                book_item = {
                    "customer": customer_name,
                    "title": title_val,
                    "ipn": ipn_val,
                    "price": float(retail_val),
                }
            elif isinstance(item, dict):
                customer_name = item.get("customer", "Unknown")
                ipn_val = item.get("ipn") or item.get("title", "")
                title_val = item.get("title") or ListingsMixin.get_inventree_part_name(
                    ipn_val
                )

                pricing_obj = item.get("pricing", {})
                if isinstance(pricing_obj, dict):
                    retail_val = pricing_obj.get("retail_price") or pricing_obj.get(
                        "price"
                    )
                else:
                    retail_val = None

                price = float(
                    retail_val
                    or item.get("price")
                    or PricingMixin.get_book_price(ipn_val)
                )

                book_item = {
                    "customer": customer_name,
                    "title": title_val,
                    "ipn": ipn_val,
                    "price": price,
                }
            else:
                continue

            if customer_name not in breakdown:
                breakdown[customer_name] = []
                customer_totals[customer_name] = 0.0

            breakdown[customer_name].append(book_item)
            item_price = book_item.get("price", 0.0)
            customer_totals[customer_name] += item_price
            grand_total += item_price

        return {
            "breakdown": breakdown,
            "customer_totals": customer_totals,
            "grand_total": grand_total,
        }

