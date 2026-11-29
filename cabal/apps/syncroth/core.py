    def process_ipn_list(self, raw_input):
        """Process a list of IPNs and return export items."""
        self.mode = "manual"

        raw_lines = [
            line.strip() for line in re.split(r"[\n\r,;\t]+", raw_input) if line.strip()
        ]

        export_items = []
        pack_consumption = {}
        pull_consumption = {}
        subscriber_pulls = {}
        processed_main_ipns = set()  # Track IPNs that are already in main list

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

        # Process Packs and Standard IPNs
        for original_ipn in ipn_lines:
            qty_match = re.search(r"[xX\*](\d+)$", original_ipn)
            requested_packs = int(qty_match.group(1)) if qty_match else 1
            clean_entry = re.sub(r"[xX\*]\d+$", "", original_ipn).strip()
            upper_ipn = clean_entry.upper()
            pack_match = re.search(r"PACK", upper_ipn)

            # Handle Pack Logic
            if pack_match:
                logger.info(f"[Syncroth:process_ipn_list] Processing pack - upper_ipn: {upper_ipn}, clean_entry: {clean_entry}")
                pack_items, updated_consumption = self.handle_packs_ratios(
                    upper_ipn, clean_entry, pack_match, requested_packs
                )
                export_items.extend(pack_items)
                for k, v in updated_consumption.items():
                    pack_consumption[k] = pack_consumption.get(k, 0) + v
                continue

            # Standard Non-Pack Item Fallback
            try:
                part = Part.objects.get(IPN=clean_entry)
                part._pack_qty = requested_packs
                part._raw_ipn = clean_entry
                export_items.append(part)
            except Part.DoesNotExist:
                logger.warning(f"SKU not found: {clean_entry}")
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

        return filtered_export_items
