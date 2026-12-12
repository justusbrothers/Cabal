# Syncroth - Comic Inventory Management System
# This module handles the core functionality for managing comic inventories,
# processing IPN lists, and generating various export formats for different platforms.
# It provides tools for tracking stock levels, processing subscriber pulls,
# handling pack ratios, and exporting data to WhatNot, WooCommerce, and other systems.

import re
from datetime import datetime

from django.db.models import Count
from django.http import HttpResponse, JsonResponse
from django.shortcuts import render
from django.utils.decorators import method_decorator
from django.views.decorators.clickjacking import xframe_options_sameorigin
from django.views.generic import View
from part.models import Part
from rest_framework.permissions import IsAuthenticated
from stock.models import StockItem, StockLocation

from cabal.logging_setup import setup_cabal_logger
from cabal.utils.constants import INVENTREE_REPORT_TEMPLATE_ID
from cabal.utils.inventree_compat import Parameter, ParameterTemplate

from .helpers import (
    get_actual_quantity,
    parse_pull_line_consumption,
)
from .parsers import (
    build_descriptiononly_data_file,
    build_inventree_data_file,
    build_whatnot_data_file,
    build_woocommerce_data_file,
)

logger = setup_cabal_logger("Syncroth")


@method_decorator(xframe_options_sameorigin, name="dispatch")
class Syncroth(View):
    permission_classes = [IsAuthenticated]
    mode = ""
    csv_text = ""

    def get(self, request):
        return self.process_request(request, request.GET)

    def post(self, request):
        return self.process_request(request, request.POST)

    def parse_input_parameters(self, source):
        """Parse all input parameters from the request."""
        return {
            "output_format": source.get("format", "").strip(),
            "parser_name": source.get("parser", "whatnot").strip(),
            "whatnot_listing_type": source.get("whatnot_listing_type", "Auction"),
            "ipn_list": source.get("ipn_list", "").strip(),
            "sub_box_pulls": source.get("sub_box_pulls", "").strip(),
            "packs": source.get("packs", "").strip(),
            "whatnot_only": source.get("whatnot_only", "").strip().lower() in (
                "1",
                "true",
                "yes",
            ),
            "selected_location_id": source.get("location", "").strip(),
            "in_stock_date_param": source.get("in_stock_date", "").strip(),
        }

    def build_combined_ipn_list(self, params):
        """Combine different IPN sources into a single list."""
        extra_ipns = []

        # Process Packs parameter
        if params["packs"]:
            extra_ipns.append(params["packs"])

        # Process Sub-Box Pulls parameter
        if params["sub_box_pulls"]:
            pull_lines = []
            for line in re.split(r"[\n\r]+", params["sub_box_pulls"]):
                line_str = line.strip()
                if line_str:
                    if ":" not in line_str and not line_str.startswith("-"):
                        pull_lines.append(f"SUB: {line_str}")
                    else:
                        pull_lines.append(line_str)
            if pull_lines:
                extra_ipns.append("\n".join(pull_lines))

        # Pull IPNs from Location filter
        if params["selected_location_id"]:
            loc_ipns = self.process_location(params["selected_location_id"])
            extra_ipns.extend([ipn for ipn in loc_ipns if ipn])

        # Pull IPNs from In-Stock Date filter
        if params["in_stock_date_param"]:
            date_ipns = self.process_date_search(params["in_stock_date_param"])
            extra_ipns.extend([ipn for ipn in date_ipns if ipn])

        # Combine extra IPNs into the manual ipn_list
        if extra_ipns:
            combined_extra = "\n".join(extra_ipns)
            return (
                f"{params['ipn_list']}\n{combined_extra}".strip()
                if params["ipn_list"]
                else combined_extra
            )

        return params["ipn_list"]

    def execute_lookup(self, ipn_list, whatnot_only):
        """Execute the appropriate lookup based on input parameters."""
        if ipn_list:
            return self.process_ipn_list(ipn_list)
        elif whatnot_only:
            return self.process_whatnot_only()
        return []

    def generate_response(self, request, export_items, params):
        """Generate the appropriate response (CSV, JSON, or template render)."""
        # Handle CSV Parse / Download Response
        csv_response = self.handle_csv_parse(
            request,
            export_items,
            params["output_format"],
            params["whatnot_listing_type"],
            params["parser_name"],
        )
        if csv_response:
            return csv_response

        # Handle AJAX response
        ajax_response = self.handle_ajax_response(request, export_items)
        if ajax_response:
            return ajax_response

        # Render template
        ipn_items = [
            getattr(item.part if isinstance(item, StockItem) else item, "IPN", "")
            for item in export_items
        ]

        context = {
            "all_locations": StockLocation.objects.all(),
            "locations": StockLocation.objects.annotate(
                num_items=Count("stock_items")
            ).filter(num_items__gt=0),
            "incomplete_parts_list": "\n".join(ipn_items) if export_items else "",
            "parts_count": len(export_items),
            "csv_text": self.csv_text,
            "mode": self.mode,
            "parser_name": params["parser_name"],
            "whatnot_listing_type": params["whatnot_listing_type"],
            "selected_location": params["selected_location_id"],
            "selected_in_stock_date": params["in_stock_date_param"],
        }

        request.export_items = export_items
        return render(request, "syncroth/data-tool.html", context)

    def process_request(self, request, source):
        """Main entry point for processing requests."""
        # Parse input parameters
        params = self.parse_input_parameters(source)

        # Build combined IPN list
        ipn_list = self.build_combined_ipn_list(params)

        # Save the unified list into session
        if ipn_list:
            request.session["active_ipn_list"] = ipn_list

        # Execute lookup
        export_items = self.execute_lookup(ipn_list, params["whatnot_only"])

        # Generate response
        return self.generate_response(request, export_items, params)

    def process_ipn_list(self, raw_input):
        """Process a list of IPNs and return export items.

        Also records every dropped IPN in ``self.skipped`` as
        {ipn, reason, detail} where reason is 'not_found' (no matching Part
        in InvenTree) or 'zero_stock' (stock aggregate <= 0 after deductions).
        """
        self.mode = "manual"
        self.skipped = []

        raw_lines = [
            line.strip() for line in re.split(r"[\n\r,;\t]+", raw_input) if line.strip()
        ]

        export_items = []
        pack_consumption = {}
        pull_consumption = {}
        subscriber_pulls = {}

        ipn_lines = []

        for line in raw_lines:
            logger.info(f"[Syncroth:process_ipn_list] Processing line: '{line}'")
            if ":" in line or line.startswith("-"):
                if ":" in line:
                    sub_name, clean_pull_line = line.split(":", 1)
                    sub_name = sub_name.strip()
                    clean_pull_line = clean_pull_line.strip()
                    logger.info(f"[Syncroth:process_ipn_list] Found subscriber pull - sub_name: '{sub_name}', clean_pull_line: '{clean_pull_line}'")
                else:
                    sub_name = None
                    clean_pull_line = line.lstrip("-").strip()
                    logger.info(f"[Syncroth:process_ipn_list] Found regular pull line - clean_pull_line: '{clean_pull_line}'")

                parsed_dict = parse_pull_line_consumption(clean_pull_line)

                for ipn, qty_deduct in parsed_dict.items():
                    clean_ipn = ipn.strip().upper()

                    pull_consumption[clean_ipn] = (
                        pull_consumption.get(clean_ipn, 0) + qty_deduct
                    )

                    # Group by subscriber if a sub name was provided
                    if sub_name:
                        if sub_name not in subscriber_pulls:
                            subscriber_pulls[sub_name] = []
                        # Add the IPN once per deduction quantity - but only add unique items for this subscriber
                        ipn_added_for_subscriber = False
                        for existing_ipn in subscriber_pulls[sub_name]:
                            if existing_ipn == clean_ipn:
                                ipn_added_for_subscriber = True
                                break

                        if not ipn_added_for_subscriber:
                            # Add the IPN once to the list (we'll handle quantity deduction properly later)
                            subscriber_pulls[sub_name].append(clean_ipn)
                logger.info(f"[Syncroth:process_ipn_list] After parsing pull line, subscriber_pulls: {subscriber_pulls}")
            else:
                ipn_lines.append(line)

        # Process regular IPNs first (most common case)
        for original_ipn in ipn_lines:
            qty_match = re.search(r"[xX\*](\d+)$", original_ipn)
            requested_packs = int(qty_match.group(1)) if qty_match else 1
            clean_entry = re.sub(r"[xX\*]\d+$", "", original_ipn).strip()
            upper_ipn = clean_entry.upper()

            # Check if this is a pack first (but only after checking for regular issues)
            pack_match = re.search(r"PACK", upper_ipn)

            if pack_match:
                logger.info(f"[Syncroth:process_ipn_list] Processing pack - upper_ipn: {upper_ipn}, clean_entry: {clean_entry}")
                pack_items, updated_consumption = self.handle_packs_ratios(
                    upper_ipn, clean_entry, pack_match, requested_packs
                )
                export_items.extend(pack_items)
                for k, v in updated_consumption.items():
                    pack_consumption[k] = pack_consumption.get(k, 0) + v
                continue
            else:
                # Standard Non-Pack Item Fallback
                try:
                    part = Part.objects.get(IPN=clean_entry)
                    part._pack_qty = requested_packs
                    part._raw_ipn = clean_entry
                    export_items.append(part)
                except Part.DoesNotExist:
                    logger.warning(f"SKU not found: {clean_entry}")
                    self.skipped.append({
                        "ipn": clean_entry,
                        "reason": "not_found",
                        "detail": "No matching Part in InvenTree",
                    })
                    continue

        # Build Virtual Custom Subscriber Packs for Whatnot Export
        for sub_name, ipn_list in subscriber_pulls.items():
            logger.info(f"[Syncroth:process_ipn_list] Building virtual subscriber pack for '{sub_name}' with {len(ipn_list)} items")
            comp_parts = []
            for ipn in ipn_list:
                try:
                    part_obj = Part.objects.get(IPN=ipn)
                    comp_parts.append(part_obj)
                except Part.DoesNotExist:
                    logger.warning(f"Subscriber pack part not found for IPN: {ipn}")
                    self.skipped.append({
                        "ipn": ipn,
                        "reason": "not_found",
                        "detail": f"Component of {sub_name}'s bundle — no matching Part in InvenTree",
                    })

            if comp_parts:
                # Use a fresh, neutral base reference
                base_part = comp_parts[0]
                current_date = datetime.now().strftime("%Y-%m-%d")

                # Create a dedicated virtual wrapper object
                virtual_pack = type("VirtualPack", (object,), {})()
                virtual_pack.pk = f"sub_{sub_name.lower()}_{current_date}"
                virtual_pack.IPN = f"SUB_BUNDLE_{sub_name.upper()}_{current_date}"
                virtual_pack.name = f"{sub_name}'s Pull List ({current_date})"
                virtual_pack.description = (
                    f"Custom weekly pull list bundle for {sub_name} on {current_date}."
                )
                virtual_pack.category = getattr(base_part, "category", None)
                virtual_pack.default_location = getattr(
                    base_part, "default_location", None
                )

                # Set pack metadata attributes
                virtual_pack._is_pack_inheritance = True
                virtual_pack._pack_components = (
                    comp_parts  # Only real comic parts here!
                )
                virtual_pack._pack_qty = 1
                virtual_pack._issues_per_pack = len(comp_parts)
                virtual_pack._pack_type = "Subscriber Pull Bundle"
                virtual_pack._pack_display_name = f"{sub_name}'s Pull List - {len(comp_parts)} Issues ({current_date})"
                virtual_pack._original_clean_ipn = (
                    f"SUB_BUNDLE_{sub_name.upper()}_{current_date}"
                )

                export_items.append(virtual_pack)

        # Apply Pack Component Deductions
        for item in export_items[:]:
            part = item.part if isinstance(item, StockItem) else item
            raw_ipn = getattr(part, "_raw_ipn", part.IPN)

            if (
                not hasattr(part, "_is_pack_inheritance")
                and raw_ipn in pack_consumption
            ):
                deduction = pack_consumption[raw_ipn]

                if hasattr(part, "_pack_qty"):
                    part._pack_qty = max(0, getattr(part, "_pack_qty", 1) - deduction)

        # Apply Sub-Box Pull Deductions
        filtered_export_items = []

        for item in export_items:
            if isinstance(item, str):
                continue

            part_obj = item.part if isinstance(item, StockItem) else item
            ipn = str(getattr(part_obj, "IPN", "") or "").strip().upper()
            base_qty = get_actual_quantity(item)

            if ipn in pull_consumption:
                deduction = pull_consumption[ipn]
                remaining_qty = max(0, base_qty - deduction)
                logger.info(f"[Syncroth:process_ipn_list] Deducting {deduction} from {ipn}, base_qty: {base_qty}, remaining: {remaining_qty}")
            else:
                remaining_qty = base_qty

            if remaining_qty > 0 or getattr(part_obj, "_is_pack_inheritance", False):
                if isinstance(item, StockItem):
                    item.quantity = remaining_qty

                item._override_qty = remaining_qty
                part_obj._override_qty = remaining_qty
                part_obj._pack_qty = remaining_qty
                part_obj._deducted_qty = remaining_qty
                part_obj.quantity = remaining_qty

                filtered_export_items.append(item)
            elif not getattr(part_obj, "_is_pack_inheritance", False):
                deduction = pull_consumption.get(ipn, 0)
                if deduction:
                    # Expected removal: stock went to a subscriber box.
                    reason = "sub_pulled"
                    detail = (
                        f"Pulled for subscriber box \u2014 stock {base_qty} "
                        f"\u2212 {deduction} sub-pull = 0 (expected)"
                    )
                else:
                    reason = "zero_stock"
                    detail = f"InvenTree stock is 0 \u2014 needs restock"
                self.skipped.append({
                    "ipn": ipn,
                    "reason": reason,
                    "detail": detail,
                })

        return filtered_export_items

    def process_whatnot_only(self):
        """Process only items listed on WhatNot."""
        field = "Listed on WhatNot"
        export_items = []

        try:
            template = ParameterTemplate.objects.get(name=field)

            listed_params = Parameter.objects.filter(
                template=template, data__in=[True, "True", "true", "1"]
            )

            export_items = list(
                Part.objects.filter(parameters__in=listed_params).distinct()
            )

            self.mode = "listed_export"
        except ParameterTemplate.DoesNotExist:
            self.mode = "empty_listed"

        return export_items

    def process_location(self, selected_location_id):
        """Process location filter."""
        try:
            self.mode = "location"
            return list(
                StockItem.objects.filter(
                    location_id=selected_location_id, quantity__gt=0
                ).values_list("part__IPN", flat=True)
            )
        except Exception as e:
            logger.error(f"Error executing location lookup: {e}", exc_info=True)
            return []

    def process_date_search(self, in_stock_date_param):
        """Process date search filter."""
        try:
            self.mode = "date_search"
            date_params = Parameter.objects.filter(
                template_id=INVENTREE_REPORT_TEMPLATE_ID,
                data__icontains=in_stock_date_param,
            )
            matching_part_ids = list(date_params.values_list("model_id", flat=True))
            return list(
                Part.objects.filter(pk__in=matching_part_ids).values_list(
                    "IPN", flat=True
                )
            )
        except Exception as e:
            logger.error(f"Error executing date-only search: {e}", exc_info=True)
            return []

    def handle_packs_ratios(self, upper_ipn, clean_entry, pack_match, requested_packs):
        """Handle pack ratio calculations."""
        logger.info(f"[Syncroth:handle_packs_ratios] Input - upper_ipn: {upper_ipn}, clean_entry: {clean_entry}, requested_packs: {requested_packs}")
        pack_consumption = {}
        export_items = []

        # Add debug logging for the regex match
        pack_match_form = re.search(r"[-]?(\d+)PACK", upper_ipn)
        logger.info(f"[Syncroth:handle_packs_ratios] pack_match_form result: {pack_match_form}")

        if pack_match_form:
            pack_start = pack_match_form.start()
            num_before = pack_match_form.group(1)
            has_explicit_num = True
            issues_per_pack = int(num_before)
            deduction_per_component = issues_per_pack
            logger.info(f"[Syncroth:handle_packs_ratios] Explicit number found - num_before: {num_before}, issues_per_pack: {issues_per_pack}")
        else:
            pack_start = upper_ipn.find("PACK")
            has_explicit_num = False
            issues_per_pack = 1
            deduction_per_component = 1
            logger.info(f"[Syncroth:handle_packs_ratios] No explicit number - pack_start: {pack_start}")

        base_ipn = clean_entry[:pack_start].rstrip("-")
        after_pack = upper_ipn[pack_match.end() :].strip()
        cover_letters = "".join([c for c in after_pack if c.isalpha()])
        logger.info(f"[Syncroth:handle_packs_ratios] base_ipn: {base_ipn}, after_pack: '{after_pack}', cover_letters: '{cover_letters}'")

        # Add more debug logging here as needed
        if not has_explicit_num and cover_letters:
            issues_per_pack = len(cover_letters)
            logger.info(f"[Syncroth:handle_packs_ratios] No explicit num, but cover letters found - setting issues_per_pack to {issues_per_pack}")

        if issues_per_pack == 5 and not cover_letters:
            cover_letters = "A"
            logger.info("[Syncroth:handle_packs_ratios] Setting cover_letters to 'A' due to 5 issues")

        if has_explicit_num:
            clean_pack_ipn = f"{base_ipn}-{issues_per_pack}PACK{cover_letters}"
        else:
            clean_pack_ipn = f"{base_ipn}-PACK{cover_letters}"

        try:
            base_part = Part.objects.get(IPN=base_ipn)

            pack_components = []
            pack_covers = []
            has_ratio = False

            for letter in cover_letters:
                if not letter.isalpha():
                    continue
                target_ipn = base_ipn if letter == "A" else f"{base_ipn}{letter}"
                try:
                    comp_part = Part.objects.get(IPN=target_ipn)
                    pack_components.append(comp_part)

                    text = f"{comp_part.name or ''} {comp_part.description or ''}"
                    scale_match = re.search(r"1[:/]\s*\d+", text, re.IGNORECASE)
                    scale = (
                        scale_match.group(0).upper().replace("/", ":").replace(" ", "")
                        if scale_match
                        else None
                    )
                    if scale:
                        has_ratio = True

                    pack_covers.append(letter if not scale else f"{letter} {scale}")

                    total_deduction = deduction_per_component * requested_packs
                    pack_consumption[target_ipn] = (
                        pack_consumption.get(target_ipn, 0) + total_deduction
                    )

                except Part.DoesNotExist:
                    logger.warning(f"Pack component part not found: {target_ipn}")
                    continue

            if pack_components:
                pack_type = "Ratio Pack" if has_ratio else "Variant Pack"

                if has_explicit_num and issues_per_pack == 5:
                    base_part._pack_display_name = (
                        f"{issues_per_pack} Issues Cover {cover_letters}"
                    )
                else:
                    base_part._pack_display_name = (
                        f"{issues_per_pack} Covers [{','.join(pack_covers)}]"
                    )

                base_part._pack_type = pack_type
                base_part._pack_components = pack_components
                base_part._pack_covers = pack_covers
                base_part._pack_qty = requested_packs
                base_part._issues_per_pack = issues_per_pack
                base_part._has_ratio = has_ratio
                base_part._is_pack_inheritance = True
                base_part._raw_ipn = base_ipn
                base_part.IPN = clean_pack_ipn
                base_part._original_clean_ipn = clean_pack_ipn
                base_part._clean_base_ipn = base_ipn

                export_items.append(base_part)

        except Part.DoesNotExist:
            logger.warning(f"Base part not found for pack: {base_ipn}")

        return export_items, pack_consumption

    def handle_csv_parse(
        self,
        request,
        export_items,
        output_format,
        whatnot_listing_type,
        parser_name,
    ):
        """Handle CSV parsing and download."""
        if export_items:
            DATA_PARSERS = {
                "description_only": build_descriptiononly_data_file,
                "inventree": build_inventree_data_file,
                "whatnot": lambda items, req: build_whatnot_data_file(
                    list(items),
                    request=req,
                    whatnot_listing_type=whatnot_listing_type,
                ),
                "woocommerce": build_woocommerce_data_file,
            }

            parser_func = DATA_PARSERS.get(parser_name, build_inventree_data_file)

            self.csv_text = parser_func(export_items, request)

        if output_format == "csv" and export_items:
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            filename = f"{self.mode or 'export'}_{timestamp}.csv"

            csv_content = (
                "\ufeff" + self.csv_text
                if not self.csv_text.startswith("\ufeff")
                else self.csv_text
            )

            response = HttpResponse(csv_content, content_type="text/csv; charset=utf-8")
            response["Content-Disposition"] = f'attachment; filename="{filename}"'
            return response

        return None

    def handle_ajax_response(self, request, export_items):
        """Handle AJAX response."""
        if request.headers.get("X-Requested-With") == "XMLHttpRequest":
            item_ipns = [
                getattr(
                    item.part if isinstance(item, StockItem) else item,
                    "IPN",
                    "",
                )
                for item in export_items
            ]
            return JsonResponse({"csv_text": self.csv_text, "items": item_ipns})
        return None
