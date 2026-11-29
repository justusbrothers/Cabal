# /plugins/Cabal/cabal/apps/syncroth/parsers.py

import csv
import io
# import logging
import re
from decimal import ROUND_HALF_UP, Decimal

from cabal.utils import (
    clean_text,
    normalize_title_trailing_the,
)

from .helpers import (
    clean_description_text,
    extract_all_components,
    format_date_str,
    get_actual_quantity,
    get_listing_price,
    get_parameter_value,
    get_part_images,
    normalize_ipn,
)

# logger = logging.getLogger("Syncroth")


# Data Files
def build_descriptiononly_data_file(items, request=None):
    output = io.StringIO()
    writer = csv.writer(output, quoting=csv.QUOTE_MINIMAL)
    writer.writerow(["pk", "IPN", "Name", "Description"])

    for item in items:
        part = item.part if hasattr(item, "part") else item

        writer.writerow([
            part.pk,
            part.IPN,
            part.name,
            part.description,
        ])

    return output.getvalue()


def build_inventree_data_file(items, request=None):
    output = io.StringIO()
    writer = csv.writer(output)

    writer.writerow([
        "pk",
        "IPN",
        "Active",
        "Category",
        "Category Name",
        "Default Location",
        "Description",
        "Image",
        "Is Template",
        "Link",
        "Name",
        "ID",
        "Variant Of",
    ])

    for item in items:
        part = item.part if hasattr(item, "part") else item
        writer.writerow([
            part.pk,
            part.IPN,
            part.active,
            part.category.pk if part.category else "",
            part.category.name if part.category else "",
            part.default_location.pk if part.default_location else "",
            part.description,
            part.image,
            part.is_template,
            part.link,
            part.name,
            part.pk,
            part.variant_of.pk if part.variant_of else "",
        ])

    return output.getvalue()


def build_whatnot_data_file(
    items,
    request=None,
    whatnot_listing_type="Auction",
):
    # logger.info(f"[Syncroth:parsers:build_whatnot_data_file] items: {items}")

    custom_suffix = ""

    if request:
        custom_suffix = (
            request.POST.get("whatnot_custom_suffix", "").strip()
            or request.GET.get("whatnot_custom_suffix", "").strip()
        )

    if custom_suffix:
        custom_suffix = re.sub(
            r"\[In Stock:\s*(\d{4}-\d{2}-\d{2})\]",
            lambda m: f"[In Stock: {format_date_str(m.group(1))}]",
            custom_suffix,
            flags=re.IGNORECASE,
        )

    output = io.StringIO()
    writer = csv.writer(output)

    writer.writerow([
        "Category",
        "Sub Category",
        "Title",
        "Description",
        "Quantity",
        "Type",
        "Price",
        "Shipping Profile",
        "Offerable",
        "Hazmat",
        "Condition",
        "Cost Per Item",
        "SKU",
        "Image URL 1",
        "Image URL 2",
        "Image URL 3",
        "Image URL 4",
        "Image URL 5",
        "Image URL 6",
        "Image URL 7",
        "Image URL 8",
    ])

    pack_deductions = {}

    # Pre-calculate pack deductions across all items
    for item in items:
        part = item.part if hasattr(item, "part") and item.part is not None else item

        is_pack_item = bool(getattr(part, "_is_pack_inheritance", False)) and bool(
            getattr(part, "_pack_components", [])
        ) and getattr(part, "_pack_type", "") != "Subscriber Pull Bundle"

        if is_pack_item:
            pack_multiplier = getattr(part, "_pack_qty", 1)
            raw_ipn = getattr(part, "IPN", None) or ""
            upper_clean_ipn = str(raw_ipn).upper()

            if re.search(r"[-]?\d+PACK", upper_clean_ipn):
                deduction_per_component = getattr(part, "_issues_per_pack", 1)
            else:
                deduction_per_component = 1

            raw_components = getattr(part, "_pack_components", []) or []
            flattened_components = []
            for comp in raw_components:
                flattened_components.extend(extract_all_components(comp))

            for component in flattened_components:
                total_books_used = pack_multiplier * deduction_per_component
                raw_comp_ipn = (
                    getattr(component, "_original_clean_ipn", None)
                    or getattr(component, "IPN", None)
                    or str(component)
                )

                comp_ipn_key = normalize_ipn(raw_comp_ipn)
                if comp_ipn_key:
                    pack_deductions[comp_ipn_key] = (
                        pack_deductions.get(comp_ipn_key, 0) + total_books_used
                    )

    running_deductions = pack_deductions.copy()

    # Process rows and output CSV
    for item in items:
        part = item.part if hasattr(item, "part") and item.part is not None else item
        raw_ipn_identifier = (
            getattr(part, "_original_clean_ipn", None)
            or getattr(part, "IPN", None)
            or str(part)
        )

        ipn_key = normalize_ipn(raw_ipn_identifier)
        raw_base_qty = get_actual_quantity(item)

        is_pack = bool(getattr(part, "_is_pack_inheritance", False)) and bool(
            getattr(part, "_pack_components", [])
        )

        if is_pack:
            qty = raw_base_qty if raw_base_qty > 0 else getattr(part, "_pack_qty", 1)
        else:
            qty = raw_base_qty

            if ipn_key in running_deductions:
                deduction = running_deductions[ipn_key]
                qty = raw_base_qty - deduction
                running_deductions[ipn_key] = max(0, deduction - raw_base_qty)

        if qty <= 0:
            continue

        condition = get_parameter_value(part, "Condition", default="Near Mint")
        imgs = []

        inferred_book_count = 1
        part_ipn_str = getattr(part, "IPN", "") or ""

        if not is_pack and part_ipn_str:
            upper_ipn = part_ipn_str.upper()
            pack_match = re.search(r"PACK", upper_ipn)

            if pack_match:
                prefix_match = re.search(r"(\d+)PACK", upper_ipn)
                if prefix_match:
                    inferred_book_count = int(prefix_match.group(1))
                else:
                    after_pack = upper_ipn[pack_match.end() :].strip()
                    after_pack = re.sub(r"[xX\*]\d+$", "", after_pack).strip()
                    cover_letters = "".join([c for c in after_pack if c.isalpha()])
                    inferred_book_count = len(cover_letters) if cover_letters else 1

        price = 0.0
        price_names = (
            [
                "WhatNot Auction Price",
                "Whatnot Auction Price",
                "WhatNot Buy Now Price",
                "Whatnot Buy Now Price",
            ]
            if whatnot_listing_type == "Auction"
            else [
                "WhatNot Buy Now Price",
                "Whatnot Buy Now Price",
                "WhatNot Auction Price",
                "Whatnot Auction Price",
            ]
        )

        if is_pack:
            desc_parts = []
            pack_components = getattr(part, "_pack_components", []) or []
            book_count = getattr(part, "_issues_per_pack", len(pack_components))
            pack_type = getattr(part, "_pack_type", "Variant Pack")
            pack_qty = getattr(part, "_pack_qty", 1)

            for component in pack_components:
                comp_price = get_listing_price(
                    component, override_param_names=price_names
                )

                if comp_price is None and hasattr(component, "parameters"):
                    for param in component.parameters.all():
                        if param.template.name.lower() in [
                            p.lower() for p in price_names
                        ]:
                            try:
                                comp_price = float(param.data)
                                break
                            except (ValueError, TypeError):
                                pass

                if comp_price:
                    if book_count == 5 and len(pack_components) == 1:
                        price += float(comp_price) * 5
                    else:
                        price += float(comp_price)

                comp_imgs = get_part_images(component, "component", max_images=8)
                if comp_imgs:
                    imgs.append(comp_imgs[0])

                comp_name = getattr(component, "name", "") or ""

                if getattr(part, "_pack_type", "") == "Subscriber Pull Bundle":
                    desc_parts.append(f"1x {comp_name}".strip())
                else:
                    comp_ipn_str = getattr(component, "IPN", "") or ""
                    last_char = comp_ipn_str[-1].upper() if comp_ipn_str else ""
                    cover_letter = last_char if last_char.isalpha() else "A"

                    cover_match = re.search(
                        r"(Cover\s+[A-Z].*)", comp_name, re.IGNORECASE
                    )
                    if cover_match:
                        variant_detail = cover_match.group(1).strip()
                    elif " - " in comp_name:
                        variant_detail = (
                            f"Cover {cover_letter} "
                            + comp_name.split(" - ", 1)[1].strip()
                        )
                    else:
                        variant_detail = f"Cover {cover_letter}"

                    desc_parts.append(f"{pack_qty}x {variant_detail}".strip())

            if price == 0.0:
                parent_price = get_listing_price(part, override_param_names=price_names)
                if parent_price:
                    price = float(parent_price)

            if price == 0.0 and hasattr(part, "parameters"):
                for param in part.parameters.all():
                    if param.template.name.lower() in [p.lower() for p in price_names]:
                        try:
                            price = float(param.data)
                            break
                        except (ValueError, TypeError):
                            pass

            if getattr(part, "_pack_type", "") == "Subscriber Pull Bundle":
                price = round(price * 0.9, 2)

            upper_ipn = part_ipn_str.upper()
            is_explicit_5pack = (
                "5PACK" in upper_ipn or getattr(part, "_pack_type", "") == "5PACK"
            )

            if getattr(part, "_pack_type", "") == "Subscriber Pull Bundle":
                num_issues = len(pack_components)
                part_name = getattr(part, "name", "Subscriber Pull List")

                # Strip out trailing ISO date string like "(2026-10-16)" from part_name if present
                part_name = re.sub(r"\s*\(\d{4}-\d{2}-\d{2}\)", "", part_name).strip()

                # Extract Month and Day from custom_suffix (e.g., "October 21" from "[In Stock: October 21, 2026]")
                date_str = ""
                if custom_suffix:
                    date_match = re.search(r"([A-Za-z]+\s+\d+)", custom_suffix)
                    if date_match:
                        date_str = date_match.group(1)

                # Insert date before "Pull List" if found
                if date_str and "Pull List" in part_name:
                    base_title = part_name.replace("Pull List", f"{date_str} Pull List")
                else:
                    base_title = part_name

                raw_title = (
                    f"{base_title} - {num_issues} Issue"
                    if num_issues == 1
                    else f"{base_title} - {num_issues} Issues"
                )
                title = normalize_title_trailing_the(raw_title)
            elif book_count == 5 and is_explicit_5pack:
                cover_display = getattr(part, "_pack_display_name", "5 Issues")
                title = f"WhatNot Host Booster Pack - 5 Issues - {cover_display}"

                if len(pack_components) > 0:
                    first_comp = pack_components[0]
                    first_comp_ipn = getattr(first_comp, "IPN", "") or ""
                    first_char = first_comp_ipn[-1].upper() if first_comp_ipn else ""
                    c_let = first_char if first_char.isalpha() else "A"
                    desc_parts = [f"{pack_qty * 5}x Cover {c_let}"]
            else:
                cover_display = getattr(
                    part, "_pack_display_name", f"{book_count} Covers"
                )
                part_name = getattr(part, "name", "") or ""
                raw_title = f"{part_name} - {pack_type} - {cover_display}"
                title = normalize_title_trailing_the(raw_title)

            desc = f"Pack includes: {'; '.join(desc_parts)};"
            true_book_count = book_count

            if price == 0.0:
                parent_price = get_listing_price(part, override_param_names=price_names)
                if parent_price:
                    price = float(parent_price)

        else:
            part_name = getattr(part, "name", "") or ""
            title = normalize_title_trailing_the(part_name)
            desc = getattr(part, "description", "")

            raw_price = get_listing_price(part, override_param_names=price_names)
            if raw_price is None and hasattr(part, "parameters"):
                for param in part.parameters.all():
                    if param.template.name.lower() in [p.lower() for p in price_names]:
                        try:
                            raw_price = float(param.data)
                            break
                        except (ValueError, TypeError):
                            pass

            price = float(raw_price) if raw_price is not None else 0.0
            true_book_count = inferred_book_count

            # Gather images
            # logger.info(f"[Syncroth:parsers:build_whatnot_data_file] part: {part}")
            imgs = get_part_images(part, "else", max_images=8)
            while len(imgs) < 8:
                imgs.append("")
            imgs = imgs[:8]

        desc = clean_description_text(desc)

        if custom_suffix:
            desc = f"{desc} {custom_suffix}".strip()

        if not is_pack and inferred_book_count == 1:
            shipping_profile = get_parameter_value(
                part, "Whatnot_ShippingProfile", "Single Comic Book"
            )
        else:
            if true_book_count == 1:
                shipping_profile = "Single Comic Book"
            elif true_book_count == 2:
                shipping_profile = "Two Issue Bundle"
            elif true_book_count == 3:
                shipping_profile = "Three Issue Bundle"
            elif true_book_count == 4:
                shipping_profile = "Four Issue Bundle"
            elif true_book_count == 5:
                shipping_profile = "Five Issue Bundle"
            else:
                shipping_profile = "1-2 lbs"

        if price == 0.0:
            ratio_match = re.search(r"\b\d+:(\d+)\b", title)
            if ratio_match:
                try:
                    price = float(ratio_match.group(1))
                except (ValueError, TypeError):
                    pass

        formatted_price = str(round(price)) if price > 0 else ""
        raw_cost = get_parameter_value(part, "Item Cost", "")
        item_cost = ""

        if raw_cost not in [None, ""]:
            try:
                d_cost = Decimal(str(raw_cost).strip())
                item_cost = str(
                    d_cost.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
                )
            except (ValueError, TypeError):
                item_cost = str(raw_cost)

        # Offerable "Yes" by default
        offerable = "Yes"

        # Sniff for listing type
        current_listing_type = whatnot_listing_type
        if getattr(part, "_pack_type", "") == "Subscriber Pull Bundle":
            # Reset values when we detect a sub bundle
            current_listing_type = "Buy Now"
            offerable = "No"

        writer.writerow([
            get_parameter_value(part, "Whatnot_Category", "Comics & Manga"),
            get_parameter_value(part, "Comic Book Age", "Modern Comics"),
            clean_text(title),
            clean_text(desc),
            str(qty),
            current_listing_type,
            formatted_price,
            shipping_profile,
            offerable,
            "Not Hazmat",
            condition,
            item_cost,
            getattr(part, "_original_clean_ipn", None) or getattr(part, "IPN", ""),
            *imgs,
        ])

    return output.getvalue()


def build_woocommerce_data_file(items, request=None):
    output = io.StringIO()
    writer = csv.writer(output)

    writer.writerow([
        "ID",
        "Type",
        "SKU",
        "Name",
        "Published",
        "Is featured?",
        "Visibility in catalog",
        "Short description",
        "Description",
        # "Date sale price starts",
        # "Date sale price ends",
        # "Tax status",
        # "Tax class",
        "In stock?",
        "Stock",
        # "Backorders allowed?",
        "Sold individually?",
        # "Weight (lbs)",
        # "Length (in)",
        # "Width (in)",
        # "Height (in)",
        "Allow customer reviews?",
        "Purchase note",
        "Sale price",
        "Regular price",
        "Categories",
        "Tags",
        "Shipping class",
        "Images",
        # "Download limit",
        # "Download expiry days",
        # "Parent",
        # "Grouped products",
        # "Upsells",
        # "Cross-sells",
        # "External URL",
        # "Button text",
        # "Position",
        # "Attribute 1 name",
        # "Attribute 1 value(s)",
        # "Attribute 1 visible",
        # "Attribute 1 global",
        # "Attribute 2 name",
        # "Attribute 2 value(s)",
        # "Attribute 2 visible",
        # "Attribute 2 global",
        # "Meta: _wpcom_is_markdown",
        # "Download 1 name",
        # "Download 1 URL",
        # "Download 2 name",
        # "Download 2 URL",
    ])

    for item in items:
        part = item.part if hasattr(item, "part") and item.part is not None else item
        part_name = getattr(part, "name", "") or ""
        title = normalize_title_trailing_the(part_name)

        imgs = get_part_images(part, "woo", max_images=8)
        while len(imgs) < 8:
            imgs.append("")
        imgs = imgs[:8]

    writer.writerow([
        part.pk,
        "Type",
        part.IPN,
        clean_text(title),
        "Published",
        "Is featured?",
        "Visibility in catalog",
        "Short description",
        part.description,
        # "Date sale price starts",
        # "Date sale price ends",
        # "Tax status",
        # "Tax class",
        "In stock?",
        "Stock",
        # "Backorders allowed?",
        "Sold individually?",
        # "Weight (lbs)",
        # "Length (in)",
        # "Width (in)",
        # "Height (in)",
        "Allow customer reviews?",
        "Purchase note",
        "Sale price",
        "Regular price",
        "Categories",
        "Tags",
        "Shipping class",
        *imgs,
        # get_parameter_value(part, "Whatnot_Category", "Comics & Manga"),
        # get_parameter_value(part, "Comic Book Age", "Modern Comics"),
        # clean_text(desc),
        # str(qty),
        # current_listing_type,
        # formatted_price,
        # shipping_profile,
        # offerable,
        # "Not Hazmat",
        # condition,
        # item_cost,
        # getattr(part, "_original_clean_ipn", None) or getattr(part, "IPN", ""),
        # *imgs,
    ])

    return output.getvalue()
