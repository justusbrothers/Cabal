# /plugins/Cabal/cabal/apps/quantify.py

import csv
import io
import logging

from django.contrib import messages
from django.contrib.admin.views.decorators import staff_member_required
from django.shortcuts import render
from django.utils.decorators import method_decorator
from django.views.decorators.clickjacking import xframe_options_sameorigin
from django.views.generic import View
from part.models import Part
from stock.models import StockItem

logger = logging.getLogger("inventree")


def run_quantify(csv_data, dry_run=True):
    """Bulk update or set stock quantities from 'IPN,stock_qty' CSV text.

    Core engine shared by the Quantify web view and in-process callers
    (e.g. Convergence's zero-stock handoff). Returns a dict:
        {preview_logs: [{ipn, action, old_qty, new_qty}],
         updated_count, created_count, errors: [str]}

    Raises ValueError when the CSV is empty or missing required columns.
    """
    csv_data = (csv_data or "").strip()
    if not csv_data:
        raise ValueError("Please provide CSV data.")

    result = {
        "preview_logs": [],
        "updated_count": 0,
        "created_count": 0,
        "errors": [],
    }

    f = io.StringIO(csv_data)
    reader = csv.DictReader(f)

    # Normalize field names to lowercase/stripped just in case
    reader.fieldnames = (
        [name.strip().lower() for name in reader.fieldnames]
        if reader.fieldnames
        else []
    )

    if not {"ipn", "stock_qty"}.issubset(reader.fieldnames):
        raise ValueError(
            "Invalid CSV format. Columns must include 'IPN' and 'stock_qty'."
        )

    for row in reader:
        ipn = (row.get("ipn") or "").strip()
        qty_str = (row.get("stock_qty") or "").strip()

        if not ipn:
            continue

        try:
            target_qty = int(qty_str)
        except ValueError:
            result["errors"].append(f"Invalid quantity '{qty_str}' for IPN {ipn}")
            continue

        # Find the part by IPN
        try:
            part = Part.objects.get(IPN=ipn)
        except Part.DoesNotExist:
            result["errors"].append(f"Part with IPN '{ipn}' not found.")
            continue
        except Part.MultipleObjectsReturned:
            part = Part.objects.filter(IPN=ipn).first()
            if part is None:
                continue

        stock_item = StockItem.objects.filter(part=part).first()

        if stock_item:
            old_qty = stock_item.quantity
            result["updated_count"] += 1
            result["preview_logs"].append({
                "ipn": ipn,
                "action": "UPDATE",
                "old_qty": old_qty,
                "new_qty": target_qty,
            })
            if not dry_run:
                stock_item.quantity = target_qty
                stock_item.save()
        else:
            result["created_count"] += 1
            result["preview_logs"].append({
                "ipn": ipn,
                "action": "CREATE",
                "old_qty": "None",
                "new_qty": target_qty,
            })
            if not dry_run:
                StockItem.objects.create(
                    part=part,
                    quantity=target_qty,
                    status=10,  # OK / Available status
                )

    return result


"""
Cabal Quantify View: Bulk update or set stock quantities using a CSV input (IPN, stock_qty)
with dry-run preview support.
"""


@method_decorator(staff_member_required, name="dispatch")
@method_decorator(xframe_options_sameorigin, name="dispatch")
class Quantify(View):
    template_name = "quantify/quantify.html"

    def get(self, request):
        return self.process_request(request, request.GET)

    def post(self, request):
        return self.process_request(request, request.POST)

    def process_request(self, request, source):
        context = {}

        csv_data = request.POST.get("csv_input", "").strip()
        is_dry_run = request.POST.get("dry_run") == "on"

        try:
            result = run_quantify(csv_data, dry_run=is_dry_run)
        except ValueError as exc:
            messages.error(request, str(exc))
            return render(request, self.template_name, context)
        except Exception as e:
            logger.error(f"❌ [Quantify Error]: {e}", exc_info=True)
            messages.error(request, f"Failed to process CSV: {e}")
            return render(request, self.template_name, context)

        # Perform actual DB commit only if not a dry run
        if not is_dry_run:
            messages.success(
                request,
                f"Successfully committed! Updated {result['updated_count']} items, created {result['created_count']} new stock entries.",
            )
        else:
            messages.info(
                request,
                f"🔍 DRY RUN COMPLETE: Would update {result['updated_count']} items and create {result['created_count']} entries. No changes were saved.",
            )

        for err in result["errors"][:5]:
            messages.warning(request, err)

        context["preview_logs"] = result["preview_logs"]
        context["is_dry_run_result"] = is_dry_run
        return render(request, self.template_name, context)