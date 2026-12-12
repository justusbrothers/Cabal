# /plugins/Cabal/cabal/apps/cerebro/core.py

import io
import json
import re

import pandas as pd
from django.http import HttpResponse, JsonResponse
from django.shortcuts import render
from django.views.decorators.clickjacking import xframe_options_sameorigin
from django.views.decorators.csrf import csrf_exempt
from openpyxl.styles import Alignment
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.table import Table, TableStyleInfo

from cabal.constants import CUSTOMER_CODE_MAP
from cabal.utils import get_ipn_for_comic_title
from cabal.utils.constants import DISCOUNT_RATE

# Same forbidden characters openpyxl's private INVALID_TITLE_REGEX uses for sheet titles
INVALID_TITLE_REGEX = re.compile(r"[\\*?:/\[\]]")


def create_excel_table(
    ws, display_name, start_row, max_row, max_col, style_name="TableStyleMedium9"
):
    """
    Helper function to convert a range into an official Excel Data Table with a clean table name.
    """
    clean_table_name = re.sub(r"\W+", "_", display_name).strip("_")
    if not clean_table_name or clean_table_name[0].isdigit():
        clean_table_name = f"Tbl_{clean_table_name}"

    end_col_letter = get_column_letter(max_col)
    table_range = f"A{start_row}:{end_col_letter}{max_row}"

    tab = Table(displayName=clean_table_name, ref=table_range)
    style = TableStyleInfo(
        name=style_name,
        showFirstColumn=False,
        showLastColumn=False,
        showRowStripes=True,
        showColumnStripes=False,
    )
    tab.tableStyleInfo = style
    ws.add_table(tab)
    return clean_table_name


def generate_customer_shorthand(customer_code):
    """
    Returns the IPN prefix and sheet/table name base for a customer.
    Checks CUSTOMER_CODE_MAP imported from constants first;
    if not found or empty, defaults to FLname format.
    """
    # First check if we have a direct mapping in CUSTOMER_CODE_MAP
    if customer_code in CUSTOMER_CODE_MAP and CUSTOMER_CODE_MAP[customer_code]:
        return CUSTOMER_CODE_MAP[customer_code]

    # If no direct mapping, fall back to generating from the code itself
    clean_str = re.sub(r"[^\w\s]", "", customer_code).strip()
    parts = clean_str.split()

    if len(parts) >= 2:
        return f"{parts[0][0].upper()}{parts[-1].capitalize()}"
    elif len(parts) == 1:
        return parts[0].capitalize()

    return "Cust"


def apply_fluffy_row_formatting(ws, start_row, max_row, max_col, price_col=None):
    """
    Applies vertical row height padding and cell alignments to make table rows spacious and centered.
    """
    ws.row_dimensions[start_row].height = 26

    for r in range(start_row, max_row + 1):
        if r > start_row:
            ws.row_dimensions[r].height = 21

        for c in range(1, max_col + 1):
            cell = ws.cell(row=r, column=c)

            if r == start_row:
                h_align = "center" if c in [1, 3, 5, 6] else "left"
            else:
                if c == 1:
                    h_align = "center"
                elif c == price_col:
                    h_align = "right"
                else:
                    h_align = "left"

            cell.alignment = Alignment(horizontal=h_align, vertical="center")


@xframe_options_sameorigin
def Cerebro(request):
    template_name = "cerebro/cerebro.html"
    
    # Import the discount rate from constants
    from cabal.utils.constants import DISCOUNT_RATE
    
    context = {
        "discount_rate": DISCOUNT_RATE,
    }
    
    return render(request, template_name, context=context)


def _build_lunar_master_sheet(writer, lunar_orders, ipn_cache):
    """Build the "🌕 Lunar Orders" master sheet: rows, data table, row formatting."""
    lunar_rows = []
    for item in lunar_orders.values():
        comic_title = item.get("comic", "")
        ipn_val = get_ipn_for_comic_title(comic_title, ipn_cache)
        customers_str = ", ".join(item.get("customers", {}).keys())

        lunar_rows.append({
            "Qty": item.get("qty"),
            "Comic Title": comic_title,
            "IPN": ipn_val,
            "Publisher": item.get("publisher"),
            "Lunar Code": item.get("lunar"),
            "FOC Date": item.get("focDate"),
            "Customer Name(s)": customers_str,
            "Price": item.get("price", 0),
        })

    df_lunar = pd.DataFrame(lunar_rows)
    df_lunar.to_excel(writer, sheet_name="🌕 Lunar Orders", startrow=0, index=False)
    ws_lunar = writer.sheets["🌕 Lunar Orders"]

    for r in range(2, 2 + len(lunar_rows)):
        ws_lunar.cell(row=r, column=8).number_format = '"$"#,##0.00'

    if lunar_rows:
        max_r = 1 + len(lunar_rows)
        create_excel_table(
            ws_lunar, "Master_Lunar_Orders", start_row=1, max_row=max_r, max_col=8
        )
        apply_fluffy_row_formatting(
            ws_lunar, start_row=1, max_row=max_r, max_col=8, price_col=8
        )


def _build_penguin_master_sheet(writer, penguin_orders, ipn_cache):
    """Build the "🐧 Penguin Orders" master sheet: rows, data table, row formatting."""
    penguin_rows = []
    for item in penguin_orders.values():
        comic_title = item.get("comic", "")
        ipn_val = get_ipn_for_comic_title(comic_title, ipn_cache)
        customers_str = ", ".join(item.get("customers", {}).keys())

        penguin_rows.append({
            "Qty": item.get("qty"),
            "Comic Title": comic_title,
            "IPN": ipn_val,
            "Publisher": item.get("publisher"),
            "UPC / ISBN": item.get("upc"),
            "FOC Date": item.get("focDate"),
            "Customer Name(s)": customers_str,
            "Price": item.get("price", 0),
        })

    df_penguin = pd.DataFrame(penguin_rows)
    df_penguin.to_excel(
        writer, sheet_name="🐧 Penguin Orders", startrow=0, index=False
    )
    ws_penguin = writer.sheets["🐧 Penguin Orders"]

    for r in range(2, 2 + len(penguin_rows)):
        ws_penguin.cell(row=r, column=8).number_format = '"$"#,##0.00'

    if penguin_rows:
        max_r = 1 + len(penguin_rows)
        create_excel_table(
            ws_penguin,
            "Master_Penguin_Orders",
            start_row=1,
            max_row=max_r,
            max_col=8,
        )
        apply_fluffy_row_formatting(
            ws_penguin, start_row=1, max_row=max_r, max_col=8, price_col=8
        )


def _build_customer_sheet(
    writer,
    customer,
    cust_obj,
    table_counter,
    ipn_cache,
    master_assigned_ipns,
):
    """Build one customer sheet with Loaded + TBD tables, appending assigned rows to the master list."""
    info = cust_obj.get("info", {})
    items = cust_obj.get("items", [])
    customer_code = str(info.get("code", "") or "")

    # Use substitute name from constants map if available, otherwise generate shorthand
    cust_shorthand = generate_customer_shorthand(customer_code)

    cust_loaded_rows = []
    cust_tbd_rows = []

    for item in items:
        qty = float(item.get("qty", 0) or 0)
        comic_title = item.get("comic", "")
        ipn_val = get_ipn_for_comic_title(comic_title, ipn_cache)
        publisher = item.get("publisher")
        lunar_code = item.get("lunar")
        foc_date = item.get("focDate")
        price = float(item.get("price", 0) or 0)

        if ipn_val != "NO_IPN_ASSIGNED":
            prefixed_ipn = f"{cust_shorthand}:{ipn_val}"
            cust_loaded_rows.append({
                "Qty": qty,
                "Comic Title": comic_title,
                "IPN": prefixed_ipn,
                "Publisher": publisher,
                "Lunar Code": lunar_code,
                "FOC Date": foc_date,
                "Price": price,
            })

            master_assigned_ipns.append({
                "Qty": qty,
                "Comic Title": comic_title,
                "Prefixed IPN": prefixed_ipn,
                "Publisher": publisher,
                "Lunar Code": lunar_code,
                "FOC Date": foc_date,
                "Price": price,
                "Customer Name": customer,
            })
        else:
            cust_tbd_rows.append({
                "Qty": qty,
                "Comic Title": comic_title,
                "IPN": "NO_IPN_ASSIGNED",
                "Publisher": publisher,
                "Lunar Code": lunar_code,
                "FOC Date": foc_date,
                "Price": price,
            })

    assigned_count = len(cust_loaded_rows)
    tbd_count = len(cust_tbd_rows)

    # Use substitute name (shorthand) for sheet tabs and table naming
    clean_name = INVALID_TITLE_REGEX.sub("-", cust_shorthand)
    clean_name = clean_name.strip("' -")
    if not clean_name:
        clean_name = "Customer"

    if tbd_count > 0:
        count_suffix = f" ({assigned_count},{tbd_count})"
    else:
        count_suffix = f" ({assigned_count})"

    max_base_len = 31 - len(count_suffix)
    truncated_base = clean_name[:max_base_len].strip("' -")
    customer_sheet_name = f"{truncated_base}{count_suffix}"

    clean_cust_identifier = (
        re.sub(r"\W+", "_", clean_name).strip("_")
        or f"Customer_{table_counter}"
    )

    # --- TABLE 1: Active Assigned Items ---
    loaded_table_name = f"{clean_cust_identifier}_Loaded"
    data_start_row_1 = 2

    if assigned_count > 0:
        qty_formula = f"=SUM({loaded_table_name}[Qty])"
        price_formula = f"=ROUND(SUM({loaded_table_name}[Price]) * {1 - DISCOUNT_RATE}, 2)"
    else:
        qty_formula = 0
        price_formula = 0.0

    cust_loaded_rows.append({
        "Qty": qty_formula,
        "Comic Title": "Total (10% Discount Applied)",
        "IPN": "",
        "Publisher": "",
        "Lunar Code": "",
        "FOC Date": "",
        "Price": price_formula,
    })

    df_loaded = pd.DataFrame(cust_loaded_rows)
    df_loaded.to_excel(
        writer, sheet_name=customer_sheet_name, startrow=0, index=False
    )

    ws_cust = writer.sheets[customer_sheet_name]

    for r in range(data_start_row_1, data_start_row_1 + len(cust_loaded_rows)):
        ws_cust.cell(row=r, column=7).number_format = '"$"#,##0.00'

    t1_max_data_row = 1 + assigned_count
    create_excel_table(
        ws_cust,
        loaded_table_name,
        start_row=1,
        max_row=t1_max_data_row,
        max_col=7,
        style_name="TableStyleMedium2",
    )
    apply_fluffy_row_formatting(
        ws_cust,
        start_row=1,
        max_row=data_start_row_1 + len(cust_loaded_rows) - 1,
        max_col=7,
        price_col=7,
    )

    # --- TABLE 2: Unassigned TBD Items ---
    if tbd_count > 0:
        tbd_table_name = f"{clean_cust_identifier}_TBD"

        t2_header_row = len(cust_loaded_rows) + 4
        t2_data_start_row = t2_header_row + 1

        tbd_qty_formula = f"=SUM({tbd_table_name}[Qty])"
        tbd_price_formula = f"=ROUND(SUM({tbd_table_name}[Price]) * {1 - DISCOUNT_RATE}, 2)"

        cust_tbd_rows.append({
            "Qty": tbd_qty_formula,
            "Comic Title": "Total Unassigned (10% Discount Applied)",
            "IPN": "",
            "Publisher": "",
            "Lunar Code": "",
            "FOC Date": "",
            "Price": tbd_price_formula,
        })

        df_tbd = pd.DataFrame(cust_tbd_rows)
        df_tbd.to_excel(
            writer,
            sheet_name=customer_sheet_name,
            startrow=t2_header_row - 1,
            index=False,
        )

        for r in range(
            t2_data_start_row, t2_data_start_row + len(cust_tbd_rows)
        ):
            ws_cust.cell(row=r, column=7).number_format = '"$"#,##0.00'

        t2_max_data_row = t2_header_row + tbd_count
        create_excel_table(
            ws_cust,
            tbd_table_name,
            start_row=t2_header_row,
            max_row=t2_max_data_row,
            max_col=7,
            style_name="TableStyleMedium5",
        )
        apply_fluffy_row_formatting(
            ws_cust,
            start_row=t2_header_row,
            max_row=t2_data_start_row + len(cust_tbd_rows) - 1,
            max_col=7,
            price_col=7,
        )

        # --- Hide clutter columns on customer sheets ---
        ws_cust.column_dimensions["E"].hidden = True  # Lunar Code
        ws_cust.column_dimensions["F"].hidden = True  # FOC Date


def _build_ipn_summary_sheet(writer, master_assigned_ipns):
    """Build the "📋 All Assigned IPNs" summary sheet when there are assigned rows."""
    if master_assigned_ipns:
        df_all_ipns = pd.DataFrame(master_assigned_ipns)
        summary_sheet_name = "📋 All Assigned IPNs"
        df_all_ipns.to_excel(
            writer, sheet_name=summary_sheet_name, startrow=0, index=False
        )
        ws_all_ipns = writer.sheets[summary_sheet_name]

        for r in range(2, 2 + len(master_assigned_ipns)):
            ws_all_ipns.cell(row=r, column=7).number_format = '"$"#,##0.00'

        max_r = 1 + len(master_assigned_ipns)
        create_excel_table(
            ws_all_ipns,
            "Master_All_Assigned_IPNs",
            start_row=1,
            max_row=max_r,
            max_col=8,
            style_name="TableStyleMedium9",
        )
        apply_fluffy_row_formatting(
            ws_all_ipns, start_row=1, max_row=max_r, max_col=8, price_col=7
        )

        # --- Hide clutter columns on customer sheets ---
        ws_all_ipns.column_dimensions["E"].hidden = True  # Lunar Code
        ws_all_ipns.column_dimensions["F"].hidden = True  # FOC Date
        ws_all_ipns.column_dimensions["H"].hidden = True  # Customer Name


def _build_rejected_sheet(writer, lunar_orders, penguin_orders, ipn_cache):
    """Build the "🚫 Rejected" sheet listing every item that has no IPN assigned.

    Only created when there is at least one rejected row (mirrors the
    conditional "📋 All Assigned IPNs" summary sheet). Existing sheets are
    untouched — this is an additional cross-cutting view of the TBD items.
    """
    rejected_rows = []

    def collect(orders, code_key, code_label):
        for item in orders.values():
            comic_title = item.get("comic", "")
            if get_ipn_for_comic_title(comic_title, ipn_cache) != "NO_IPN_ASSIGNED":
                continue
            rejected_rows.append({
                "Qty": item.get("qty"),
                "Comic Title": comic_title,
                "Publisher": item.get("publisher"),
                "Code Type": code_label,
                "Lunar Code / UPC": item.get(code_key),
                "FOC Date": item.get("focDate"),
                "Customer Name(s)": ", ".join(item.get("customers", {}).keys()),
                "Price": item.get("price", 0),
                "Reason": "No IPN assigned — resolve before Syncroth",
            })

    collect(lunar_orders, "lunar", "Lunar")
    collect(penguin_orders, "upc", "UPC / ISBN")

    if not rejected_rows:
        return

    df_rejected = pd.DataFrame(rejected_rows)
    sheet_name = "🚫 Rejected"
    df_rejected.to_excel(writer, sheet_name=sheet_name, startrow=0, index=False)
    ws_rejected = writer.sheets[sheet_name]

    for r in range(2, 2 + len(rejected_rows)):
        ws_rejected.cell(row=r, column=8).number_format = '"$"#,##0.00'

    max_r = 1 + len(rejected_rows)
    create_excel_table(
        ws_rejected,
        "Master_Rejected_Items",
        start_row=1,
        max_row=max_r,
        max_col=9,
    )
    apply_fluffy_row_formatting(
        ws_rejected, start_row=1, max_row=max_r, max_col=9, price_col=8
    )


def _autofit_columns(writer):
    """Auto-fit column widths nicely and spacious across all sheets."""
    for sheet in writer.sheets.values():
        for col in sheet.columns:
            max_len = 0
            col_letter = col[0].column_letter
            for cell in col:
                if cell.value is not None:
                    cell_str = str(cell.value)
                    if cell_str.startswith("="):
                        cell_len = 12
                    else:
                        cell_len = len(cell_str)
                    max_len = max(max_len, cell_len)

            sheet.column_dimensions[col_letter].width = max(max_len + 5, 12)


def _build_download_response(output):
    """Wrap the finished workbook buffer in an xlsx attachment HttpResponse."""
    output.seek(0)
    response = HttpResponse(
        output.read(),
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
    response["Content-Disposition"] = (
        'attachment; filename="Filtered_Comic_Geeks_Orders.xlsx"'
    )
    return response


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

    ipn_cache = {}
    master_assigned_ipns = []
    output = io.BytesIO()

    with pd.ExcelWriter(output, engine="openpyxl") as writer:
        # --- 1. Lunar Master Orders Sheet ---
        _build_lunar_master_sheet(writer, lunar_orders, ipn_cache)

        # --- 2. Penguin Master Orders Sheet ---
        _build_penguin_master_sheet(writer, penguin_orders, ipn_cache)

        # --- 3. Customer Order Sheets (Both Tables on One Sheet) ---
        table_counter = 1
        for customer, cust_obj in parsed_customers.items():
            _build_customer_sheet(
                writer,
                customer,
                cust_obj,
                table_counter,
                ipn_cache,
                master_assigned_ipns,
            )
            table_counter += 1

        # --- 4. All Assigned IPNs Master Summary Sheet ---
        _build_ipn_summary_sheet(writer, master_assigned_ipns)

        # --- 5. Rejected Items (No IPN Assigned) Sheet ---
        _build_rejected_sheet(writer, lunar_orders, penguin_orders, ipn_cache)

        # --- 6. Auto-fit column widths nicely and spacious across all sheets ---
        _autofit_columns(writer)

    return _build_download_response(output)
