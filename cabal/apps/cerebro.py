import io
import json
import re

import pandas as pd
from django.http import HttpResponse, JsonResponse
from django.shortcuts import render
from django.views.decorators.clickjacking import xframe_options_sameorigin
from django.views.decorators.csrf import csrf_exempt

from cabal.utils import get_ipn_for_comic_title


@xframe_options_sameorigin
def Cerebro(request):
    template_name = "cerebro/cerebro.html"
    return render(request, template_name, context={})


@csrf_exempt
def generate_excel(request):
    if request.method != "POST":
        return JsonResponse({"error": "POST request required"}, status=400)

    try:
        data = json.loads(request.body)
    except json.JSONDecodeError:
        return JsonResponse({"error": "Invalid JSON payload"}, status=400)

    lunar_orders = data.get("lunarOrders", {})
    penguin_orders = data.get("penguinOrders", {})
    parsed_customers = data.get("parsedCustomers", {})

    # Shared cache across the request execution to prevent redundant DB queries for duplicate comic titles
    ipn_cache = {}

    output = io.BytesIO()

    with pd.ExcelWriter(output, engine="openpyxl") as writer:
        # --- 1. Lunar Orders Sheet ---
        lunar_rows = []
        for item in lunar_orders.values():
            comic_title = item.get("comic", "")
            ipn_val = get_ipn_for_comic_title(comic_title, ipn_cache)
            customers_str = ", ".join(item.get("customers", {}).keys())

            lunar_rows.append({
                "Total Qty": item.get("qty"),
                "Comic Title": comic_title,
                "IPN": ipn_val,
                "Publisher": item.get("publisher"),
                "Lunar Code": item.get("lunar"),
                "FOC Date": item.get("focDate"),
                "Customer Name(s)": customers_str,
                "Price": f"${item.get('price', 0)}",
            })

        df_lunar = pd.DataFrame(lunar_rows)
        df_lunar.to_excel(writer, sheet_name="🌕 Lunar Orders", startrow=2, index=False)
        ws_lunar = writer.sheets["🌕 Lunar Orders"]
        ws_lunar.cell(
            row=1, column=1, value="LUNAR DISTRIBUTION - FILTERED MASTER ORDERS"
        )

        # --- 2. Penguin Orders Sheet ---
        penguin_rows = []
        for item in penguin_orders.values():
            comic_title = item.get("comic", "")
            ipn_val = get_ipn_for_comic_title(comic_title, ipn_cache)
            customers_str = ", ".join(item.get("customers", {}).keys())

            penguin_rows.append({
                "Total Qty": item.get("qty"),
                "Comic Title": comic_title,
                "IPN": ipn_val,
                "Publisher": item.get("publisher"),
                "UPC / ISBN": item.get("upc"),
                "FOC Date": item.get("focDate"),
                "Customer Name(s)": customers_str,
                "Price": f"${item.get('price', 0)}",
            })

        df_penguin = pd.DataFrame(penguin_rows)
        df_penguin.to_excel(
            writer, sheet_name="🐧 Penguin Orders", startrow=2, index=False
        )
        ws_penguin = writer.sheets["🐧 Penguin Orders"]
        ws_penguin.cell(
            row=1,
            column=1,
            value="PENGUIN RANDOM HOUSE - FILTERED MASTER ORDERS",
        )

        # --- 3. Customer Order Sheets ---
        for customer, cust_obj in parsed_customers.items():
            info = cust_obj.get("info", {})
            items = cust_obj.get("items", [])

            cust_rows = []
            total_qty = 0
            raw_total_price = 0.0

            for item in items:
                comic_title = item.get("comic", "")
                ipn_val = get_ipn_for_comic_title(comic_title, ipn_cache)

                qty = float(item.get("qty", 0) or 0)
                price = float(item.get("price", 0) or 0)
                total_qty += qty
                raw_total_price += price

                cust_rows.append({
                    "Qty": item.get("qty"),
                    "Comic Title": comic_title,
                    "IPN": ipn_val,
                    "Publisher": item.get("publisher"),
                    "Lunar Code": item.get("lunar"),
                    "FOC Date": item.get("focDate"),
                    "Price": f"${price}",
                })

            discounted_total = raw_total_price * 0.9

            # Append summary row
            cust_rows.append({
                "Qty": total_qty,
                "Comic Title": "Total (10% Discount Applied)",
                "IPN": "",
                "Publisher": "",
                "Lunar Code": "",
                "FOC Date": "",
                "Price": f"${discounted_total:.2f}",
            })

            df_cust = pd.DataFrame(cust_rows)

            # Excel sheet names have a max length of 31 characters and invalid character restrictions
            safe_sheet_name = re.sub(r"[\\/*?:\[\]]", "", customer)[:31]
            if not safe_sheet_name:
                safe_sheet_name = "Customer"

            df_cust.to_excel(
                writer, sheet_name=safe_sheet_name, startrow=6, index=False
            )
            ws_cust = writer.sheets[safe_sheet_name]

            # Header details
            ws_cust.cell(row=1, column=1, value="CUSTOMER ORDER SHEET")
            ws_cust.cell(row=2, column=1, value="Customer:")
            ws_cust.cell(row=2, column=2, value=customer)
            ws_cust.cell(row=3, column=1, value="Customer Code:")
            ws_cust.cell(row=3, column=2, value=info.get("code", ""))
            ws_cust.cell(row=4, column=1, value="Email:")
            ws_cust.cell(row=4, column=2, value=info.get("email", ""))
            ws_cust.cell(row=5, column=1, value="Phone:")
            ws_cust.cell(row=5, column=2, value=info.get("phone", ""))

        # --- 4. Auto-fit column widths across all sheets ---
        for sheet in writer.sheets.values():
            for col in sheet.columns:
                max_len = 0
                col_letter = col[0].column_letter
                for cell in col:
                    if cell.value is not None:
                        max_len = max(max_len, len(str(cell.value)))
                sheet.column_dimensions[col_letter].width = max(max_len + 3, 10)

    output.seek(0)
    response = HttpResponse(
        output.read(),
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
    response["Content-Disposition"] = (
        'attachment; filename="Filtered_Comic_Geeks_Orders.xlsx"'
    )
    return response
