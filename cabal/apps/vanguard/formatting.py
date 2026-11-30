# /plugins/Cabal/cabal/apps/vanguard/formatting.py

import re

from .listings import ListingsMixin


class FormattingMixin:
    """Formatting and text-parsing methods (split from VanguardParser)."""

    @staticmethod
    def get_cover_a_ipn(pack_ipn):
        clean_ipn = pack_ipn.strip()
        base_ipn = re.sub(
            r"[-_]PACK[A-Z]*(?:[xX]\d+)?$", "", clean_ipn, flags=re.IGNORECASE
        )
        return base_ipn


    @classmethod
    def parse_sub_pulls_by_customer(cls, raw_text):
        grouped_pulls = {}

        lines = [
            line.strip() for line in re.split(r"[\r\n]+", raw_text) if line.strip()
        ]

        for line in lines:
            if ":" in line:
                customer, ipn = line.split(":", 1)
                customer = customer.strip().title()
                ipn = ipn.strip()
            else:
                customer = "General Pulls"
                ipn = line.strip()

            formatted_title = ListingsMixin.get_inventree_part_name(ipn)

            if customer not in grouped_pulls:
                grouped_pulls[customer] = []
            grouped_pulls[customer].append(formatted_title)

        return grouped_pulls


    @staticmethod
    def extract_covers_from_text(text, multiplier=1):
        components = []
        text_upper = text.upper()

        # Check for trailing multiplier like 'x2' or '-x2' embedded directly in text
        mult_match = re.search(r"[-_]?X(\d+)$", text_upper)
        if mult_match:
            multiplier = int(mult_match.group(1))
            text_upper = text_upper[: mult_match.start()].strip()
        bracket_match = re.search(r"\[([A-Z\s,]+)\]", text_upper)
        if bracket_match:
            covers = [c.strip() for c in bracket_match.group(1).split(",") if c.strip()]

            for c in covers:
                if c != "X":  # Exclude non-existent Cover X
                    components.append((multiplier, c))

            return components

        ipn_pack_match = re.search(
            r"(?:PACK|SET|COVERS?)(?:-|\s+)?([A-Z]{2,10})", text_upper
        )
        if ipn_pack_match:
            raw_letters = list(ipn_pack_match.group(1))
            # Strip out 'X' if it was captured as part of a trailing x2 pattern
            letters = [letter for letter in raw_letters if letter != "X"]

            for letter in letters:
                components.append((multiplier, letter))

            return components

        if "COVER" in text_upper:
            matches = re.findall(r"(?:COVER|VARIANT)\s*([A-Z0-9]+)", text_upper)

            if matches:
                unique_covers = [c for c in dict.fromkeys(matches) if c != "X"]

                for c in unique_covers:
                    components.append((multiplier, c))

                return components

        raw_items = [i.strip() for i in re.split(r"[;,]", text) if i.strip()]
        if len(raw_items) > 1:
            for item in raw_items:
                clean_item = re.sub(
                    r"^\d+\s*x\s*", "", item, flags=re.IGNORECASE
                ).strip()

                if clean_item.upper() != "X":
                    components.append((multiplier, clean_item))

            return components

        return []


    @classmethod
    def parse_pack_entry(cls, raw_line):
        line = raw_line.strip()
        if not line:
            return None

        qty = 1

        # Check for trailing multiplier like '-x2', '_x2', or 'x2'
        mult_match = re.search(r"(?:[-_\s]?x|[-_]X)(\d+)$", line, re.IGNORECASE)
        if mult_match:
            qty = int(mult_match.group(1))
            line = line[: mult_match.start()].strip()
        else:
            # Check for leading quantity (e.g. 2x IPN)
            qty_match = re.match(r"^(\d+)\s*x\s*(.+)$", line, re.IGNORECASE)
            if qty_match:
                qty = int(qty_match.group(1))
                line = qty_match.group(2).strip()

        base_ipn = cls.get_cover_a_ipn(line)
        base_title = ListingsMixin.get_inventree_part_name(base_ipn)

        if "Variant Pack" not in base_title and "Pack" not in base_title:
            pack_title = f"{base_title} Variant Pack"
        else:
            pack_title = base_title

        raw_components = cls.extract_covers_from_text(line, multiplier=qty)
        formatted_components = []

        if raw_components:
            for mult, cover_val in raw_components:
                cover_letter = cover_val.upper()

                # Skip if cover letter is 'X'
                if cover_letter == "X":
                    continue

                if cover_letter == "A":
                    component_ipn = base_ipn
                elif len(cover_letter) <= 2:
                    component_ipn = f"{base_ipn}{cover_letter}"
                else:
                    component_ipn = cover_val

                full_comp_title = ListingsMixin.get_inventree_part_name(component_ipn)
                formatted_components.append(f"{mult}x {full_comp_title}")
        else:
            formatted_components = [f"{qty}x {ListingsMixin.get_inventree_part_name(line)}"]

        return {
            "IPN": line,
            "Title": pack_title,
            "Description": line,
            "quantity": qty,
            "is_pack": True,
            "components": formatted_components,
        }


    @staticmethod
    def parse_textarea_input(text):
        if not text:
            return []
        return [line.strip() for line in re.split(r"[\r\n]+", text) if line.strip()]


    @staticmethod
    def get_item_data(item):
        if isinstance(item, dict):
            title = (
                item.get("Title") or item.get("name") or item.get("Description") or ""
            )
            ipn = item.get("IPN") or item.get("part_ipn") or ""
            is_pack = (
                "components" in item
                or "PACK" in ipn.upper()
                or "PACK" in title.upper()
                or "SET" in title.upper()
            )
        else:
            part = getattr(item, "part", item)
            title = (
                getattr(part, "name", "")
                or getattr(part, "title", "")
                or getattr(part, "description", "")
            )
            ipn = getattr(part, "IPN", "")
            is_pack = (
                getattr(part, "_is_pack_inheritance", False)
                or "PACK" in ipn.upper()
                or "PACK" in title.upper()
                or "SET" in title.upper()
            )

        return title, ipn, is_pack


    @staticmethod
    def get_pack_components(item):
        if isinstance(item, dict) and "components" in item:
            return item["components"]

        return []

