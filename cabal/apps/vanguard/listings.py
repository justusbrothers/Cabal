# /plugins/Cabal/cabal/apps/vanguard/listings.py

import logging
import re
from collections import Counter
from datetime import date, datetime, timedelta

from django.db.models import Q, Sum
from part.models import Part

from cabal.utils.constants import INVENTREE_REPORT_TEMPLATE_ID
from cabal.utils.inventree_compat import Parameter

logger = logging.getLogger("Vanguard")

try:
    from part.models import Part
except ImportError:
    try:
        from InvenTree.models import Part
    except ImportError:
        Part = None


class ListingsMixin:
    """Listings and InvenTree lookup methods (split from VanguardParser)."""

    @staticmethod
    def get_inventree_part_name(ipn):
        clean_ipn = ipn.strip()

        # 1. Try InvenTree ORM Query
        #    Name-based fallbacks prefer the most recently created part so
        #    duplicate names (re-issues with new IPNs) resolve to the newest.
        if Part is not None:
            part = (
                Part.objects.filter(IPN__iexact=clean_ipn).first()
                or Part.objects.filter(name__iexact=clean_ipn)
                .order_by("-creation_date")
                .first()
                or Part.objects.filter(name__icontains=clean_ipn)
                .order_by("-creation_date")
                .first()
            )
            if part:
                return part.name or part.description or clean_ipn

        # 2. Match patterns like 'Thepatron-001-Packab' or 'Doomquest-003-Packabcd'
        pack_end_pattern = re.compile(
            r"^(?:CB_[A-Z0-9]+_)?([A-Z0-9_]+)-(\d+)-PACK([A-Z]*)$", re.IGNORECASE
        )
        match_end = pack_end_pattern.match(clean_ipn)
        if match_end:
            series_name = match_end.group(1).replace("_", " ").title()
            issue_num = match_end.group(2).lstrip("0") or "0"
            covers = match_end.group(3).upper()
            if covers:
                cover_str = ", ".join(list(covers))
                return f"{series_name} #{issue_num} Variant Pack (Covers {cover_str})"
            return f"{series_name} #{issue_num} Variant Pack"

        # 3. Match patterns like 'CB_IMG_GEIGER_V2_PACK-024'
        pack_mid_pattern = re.compile(
            r"^(?:CB_[A-Z0-9]+_)?([A-Z0-9_]+)_(?:PACK|SET|BOX)-(\d+)([A-Z0-9]*)$",
            re.IGNORECASE,
        )
        match_mid = pack_mid_pattern.match(clean_ipn)
        if match_mid:
            series_name = match_mid.group(1).replace("_", " ").title()
            issue_num = match_mid.group(2).lstrip("0") or "0"
            return f"{series_name} #{issue_num} Variant Pack"

        # 4. Standard issue pattern (e.g. 'CB_IMG_GEIGER_V2-024B' or 'Thepatron-001A')
        pattern = re.compile(
            r"^(?:CB_[A-Z0-9]+_)?([A-Z0-9_]+)-(\d+)([A-Z0-9]*)$", re.IGNORECASE
        )
        match = pattern.match(clean_ipn)
        if match:
            series_name = match.group(1).replace("_", " ").title()
            issue_num = match.group(2).lstrip("0") or "0"
            variant = match.group(3)
            variant_str = f" Cover {variant}" if variant else ""
            return f"{series_name} #{issue_num}{variant_str}"

        # 5. Final Fallback
        clean_text = (
            re.sub(r"^CB_[A-Z0-9]+_", "", clean_ipn).replace("_", " ").replace("-", " ")
        )
        clean_text = re.sub(
            r"\bPACK([A-Z]*)\b", r"Variant Pack \1", clean_text, flags=re.IGNORECASE
        )
        return clean_text.title().strip()


    @staticmethod
    def get_ipns_by_param_date(target_date_str):
        """
        Queries InvenTree using Syncroth's exact Parameter model_id strategy.
        """
        clean_date = target_date_str.strip() if target_date_str else ""
        if not clean_date or Parameter is None or Part is None:
            return []

        # Find matching parameters for the customer pricing report template
        date_params = Parameter.objects.filter(
            template_id=INVENTREE_REPORT_TEMPLATE_ID,
            data__icontains=clean_date,
        )

        # Extract the related Part Primary Keys via model_id
        matching_part_ids = list(date_params.values_list("model_id", flat=True))

        # Query Part table by extracted PKs
        parts = Part.objects.filter(pk__in=matching_part_ids)

        ipns = []
        for part in parts:
            part_ipn = getattr(part, "IPN", None) or getattr(part, "name", None)
            if part_ipn:
                ipns.append(part_ipn.strip())

        return list(dict.fromkeys(ipns))


    @classmethod
    def recommend_packs_from_ipns(cls, ipn_list=None, min_stock=2, sub_ipns=None):
        """
        Recommends multi-issue packs. Correctly normalizes base parts and variant letters
        (treating numbers without trailing letters as cover 'A') and subtracts sub_ipns.
        """
        MIN_REQUIRED_STOCK = max(1, int(min_stock or 1))

        if Part is None or not ipn_list:
            return []

        # 1. Clean, normalize, and count input tokens/IPNs
        raw_tokens = []
        if isinstance(ipn_list, str):
            raw_tokens = ipn_list.split()
        elif isinstance(ipn_list, list):
            for item in ipn_list:
                raw_tokens.extend(str(item).split())

        target_tokens = [t.strip().upper() for t in raw_tokens if t.strip()]
        if not target_tokens:
            return []

        # Regex to split base issue (e.g. 'CB_IMG_ROOKEXODUS-011') and optional variant letter ('B', 'C', etc.)
        # Group 1: Base prefix/number (e.g. 'CB_IMG_ROOKEXODUS-011')
        # Group 2: Optional variant letter (e.g. 'B')
        variant_pattern = re.compile(r"^(.*-\d+)([A-Z])?$", re.IGNORECASE)

        # Parse and count sub_ipns into a normalized map: (base_ipn, variant_letter) -> count
        sub_counts = Counter()
        if sub_ipns:
            raw_sub_lines = []
            if isinstance(sub_ipns, str):
                raw_sub_lines = sub_ipns.splitlines()
            elif isinstance(sub_ipns, list):
                raw_sub_lines = sub_ipns

            for line in raw_sub_lines:
                line_str = str(line).strip()
                if not line_str:
                    continue

                # Strip customer prefix if present (e.g. "Arik:CB_...")
                if ":" in line_str:
                    remainder = line_str.split(":")[-1].strip()
                else:
                    remainder = line_str

                for token in remainder.split():
                    clean_token = token.strip().upper()
                    if not clean_token:
                        continue

                    match = variant_pattern.match(clean_token)
                    if match:
                        base = match.group(1).upper()
                        # If no letter after digits, default to 'A'
                        letter = (match.group(2) or "A").upper()
                        sub_counts[(base, letter)] += 1

        logger.debug("Vanguard: Normalized sub_counts: %s", dict(sub_counts))

        # Track appearance order of base prefixes
        base_prefix_order = []
        seen_prefixes = set()

        for token in target_tokens:
            match = variant_pattern.match(token)
            if match:
                prefix = match.group(1).upper()
                if prefix not in seen_prefixes:
                    seen_prefixes.add(prefix)
                    base_prefix_order.append(prefix)

        if not base_prefix_order:
            return []

        # 2. Query all database parts under matching base prefixes
        prefix_query = Q()
        for prefix in base_prefix_order:
            prefix_query |= Q(IPN__istartswith=prefix)

        query = Part.objects.filter(prefix_query)

        grouped_issues = {}
        variant_stock_map = {}

        for part in query:
            clean_ipn = part.IPN.strip().upper() if part.IPN else ""
            if not clean_ipn or "PACK" in clean_ipn:
                continue

            match = variant_pattern.match(clean_ipn)
            if not match:
                continue

            base_ipn = match.group(1).upper()
            if base_ipn not in seen_prefixes:
                continue

            # Default to 'A' if there is no letter following the issue number digits
            variant_letter = (match.group(2) or "A").upper()

            # Calculate actual stock from DB
            actual_qty = 0
            if hasattr(part, "stock_items"):
                stock_sum = part.stock_items.filter(quantity__gt=0).aggregate(
                    total=Sum("quantity")
                )["total"]
                actual_qty = int(stock_sum) if stock_sum else 0
            elif hasattr(part, "in_stock"):
                actual_qty = int(part.in_stock)

            # Subtract matched sub_ipns quantity using (base_ipn, variant_letter)
            subtraction_amt = sub_counts.get((base_ipn, variant_letter), 0)
            adjusted_qty = max(0, actual_qty - subtraction_amt)

            logger.debug(
                "Part: %s (Base: %s, Cover: %s) | DB Qty: %s | Subtracted: %s | Adjusted Qty: %s",
                clean_ipn,
                base_ipn,
                variant_letter,
                actual_qty,
                subtraction_amt,
                adjusted_qty,
            )

            variant_stock_map[clean_ipn] = adjusted_qty

            if base_ipn not in grouped_issues:
                grouped_issues[base_ipn] = {}

            grouped_issues[base_ipn][variant_letter] = {
                "qty": adjusted_qty,
                "ipn": clean_ipn,
                "has_stock": adjusted_qty >= MIN_REQUIRED_STOCK,
            }

        recommendations = []

        for base_ipn, covers_map in grouped_issues.items():
            # 1. STRICT FILTER: Only include covers that meet or exceed min_stock AFTER sub subtraction
            available_covers = sorted([
                letter for letter, data in covers_map.items() if data["has_stock"]
            ])

            # 2. Require AT LEAST 2 qualifying covers with sufficient stock to form a pack set
            if len(available_covers) < 2:
                continue

            # Build cover details list for all variants found
            all_covers_sorted = sorted(covers_map.keys())
            cover_details = []
            for letter in all_covers_sorted:
                is_eligible = covers_map[letter]["has_stock"]
                cover_details.append({
                    "letter": str(letter),
                    "qty": int(covers_map[letter]["qty"]),
                    "has_stock": bool(is_eligible),
                })

            # Ensure minimum stock threshold holds across all selected available covers
            min_cover_qty = min(covers_map[c]["qty"] for c in available_covers)
            if min_cover_qty < MIN_REQUIRED_STOCK:
                continue

            # Deduct stock allocated for this recommendation from variant_stock_map
            for c in available_covers:
                comp_ipn = covers_map[c]["ipn"]
                if comp_ipn in variant_stock_map:
                    variant_stock_map[comp_ipn] = max(
                        0, variant_stock_map[comp_ipn] - min_cover_qty
                    )

            cover_letters_str = "".join(available_covers)
            pack_ipn = f"{base_ipn}-PACK{cover_letters_str}"
            base_title = ListingsMixin.get_inventree_part_name(base_ipn)
            has_missing_cover = any(not cover["has_stock"] for cover in cover_details)

            recommendations.append({
                "recommended_pack_ipn": pack_ipn,
                "title": f"{base_title} Set ({', '.join(available_covers)})",
                "base_ipn": base_ipn,
                "available_covers": available_covers,
                "cover_details": cover_details,
                "has_missing_cover": has_missing_cover,
                "cover_count": len(available_covers),
                "max_buildable_packs": min_cover_qty,
            })

        order_map = {prefix: idx for idx, prefix in enumerate(base_prefix_order)}
        recommendations.sort(key=lambda x: order_map.get(x["base_ipn"], 999999))

        return recommendations


    @staticmethod
    def get_inventree_part_obj(ipn):
        """Retrieve the InvenTree Part object by its IPN (part number) or pk."""
        if not ipn:
            return None
        try:
            return Part.objects.filter(IPN=ipn).first()
        except Exception:
            try:
                return Part.objects.filter(pk=ipn).first()
            except Exception:
                return None


    @staticmethod
    def filter_ipns_by_creation_date(ipn_list, added_since):
        """Filters a list of IPNs based on whether their associated part/item creation date matches or exceeds the added_since threshold.

        Accepts:
          - A date string in YYYY-MM-DD format (filters by date >= that date)
          - An integer string representing minutes (e.g. "30") — filters to items
            created within the last N minutes
        """
        if not added_since:
            return ipn_list

        from django.utils import timezone

        # Determine the cutoff threshold
        min_datetime = None  # datetime-aware cutoff for minute-based filtering
        min_date = None      # date-only cutoff for YYYY-MM-DD filtering

        stripped = str(added_since).strip()

        if stripped.isdigit():
            # Minutes-based: "30" means last 30 minutes
            try:
                minutes_ago = int(stripped)
                min_datetime = timezone.now() - timedelta(minutes=minutes_ago)
            except (ValueError, OverflowError):
                return ipn_list
        else:
            # Date-based: "2026-12-16"
            try:
                min_date = datetime.strptime(stripped, "%Y-%m-%d").date()
            except Exception:
                return ipn_list

        filtered = []

        for ipn in ipn_list:
            part = ListingsMixin.get_inventree_part_obj(ipn)
            creation_dt = getattr(part, "creation_date", None) or getattr(
                part, "updated", None
            )

            if not creation_dt:
                filtered.append(ipn)
                continue

            # Ensure we have a datetime for comparison
            if isinstance(creation_dt, date) and not isinstance(creation_dt, datetime):
                # Date-only — convert to midnight datetime
                creation_dt = datetime(creation_dt.year, creation_dt.month, creation_dt.day)

            # Make timezone-aware if needed (Django may return naive datetimes)
            if timezone.is_naive(creation_dt):
                creation_dt = timezone.make_aware(creation_dt)

            try:
                if min_datetime is not None:
                    # Minute-based comparison
                    logger.debug(f"IPN {ipn}: creation_dt={creation_dt}, min_datetime={min_datetime}, passes={creation_dt >= min_datetime}")
                    if creation_dt >= min_datetime:
                        filtered.append(ipn)
                elif min_date is not None:
                    # Date-based comparison (original behavior)
                    if creation_dt.date() >= min_date:
                        filtered.append(ipn)
            except Exception:
                filtered.append(ipn)

        return filtered

