# /plugins/Cabal/cabal/apps/nightwatch/views.py

"""Nightwatch — Django views for hub, import, week detail, dashboards, and overlap."""

import logging
from datetime import date

from django.contrib.admin.views.decorators import staff_member_required
from django.shortcuts import render
from django.utils.decorators import method_decorator
from django.views import View
from django.views.decorators.clickjacking import xframe_options_sameorigin

from .core import (
    _ensure_db_tables,
    delete_week,
    get_all_weeks,
    get_lunar_trends,
    get_overlap,
    get_penguin_trends,
    get_week_lines,
    import_week,
    import_sales_week,
    purge_all,
    get_series_performance,
)
from .parsers import compute_content_hash, parse_csv_file

logger = logging.getLogger("Nightwatch")


# ---------------------------------------------------------------------------
# Hub — overview of all weeks
# ---------------------------------------------------------------------------

@method_decorator(staff_member_required, name="dispatch")
@method_decorator(xframe_options_sameorigin, name="dispatch")
class NightwatchHub(View):
    template_name = "nightwatch/nightwatch.html"

    def get(self, request):
        _ensure_db_tables()
        weeks = get_all_weeks()

        lunar_weeks = [w for w in weeks if w["distributor"] == "lunar"]
        penguin_weeks = [w for w in weeks if w["distributor"] == "penguin"]

        context = {
            "title": "Nightwatch — Order Intelligence",
            "weeks": weeks,
            "lunar_weeks": lunar_weeks,
            "penguin_weeks": penguin_weeks,
            "total_weeks": len(weeks),
        }
        return render(request, self.template_name, context)


# ---------------------------------------------------------------------------
# Import — upload CSVs + week management
# ---------------------------------------------------------------------------

@method_decorator(staff_member_required, name="dispatch")
@method_decorator(xframe_options_sameorigin, name="dispatch")
class NightwatchImport(View):
    template_name = "nightwatch/import.html"

    def get(self, request):
        _ensure_db_tables()
        weeks = get_all_weeks()
        context = {
            "title": "Nightwatch — Import",
            "weeks": weeks,
            "import_reports": [],
            "errors": [],
        }
        return render(request, self.template_name, context)

    def post(self, request):
        _ensure_db_tables()
        weeks = get_all_weeks()
        import_reports = []
        errors = []

        # Handle purge-all
        if request.POST.get("action") == "purge_all":
            purge_all()
            weeks = get_all_weeks()
            import_reports.append({"status": "success", "message": "All data purged."})
            context = {
                "title": "Nightwatch — Import",
                "weeks": weeks,
                "import_reports": import_reports,
                "errors": errors,
            }
            return render(request, self.template_name, context)

        # Handle single-week delete
        if request.POST.get("action") == "delete_week":
            distributor = request.POST.get("distributor", "")
            week_date_str = request.POST.get("week_date", "")
            record_type = request.POST.get("record_type", "delivery")
            if distributor and week_date_str:
                try:
                    wd = date.fromisoformat(week_date_str)
                    delete_week(distributor, wd, record_type)
                    weeks = get_all_weeks()
                    import_reports.append({
                        "status": "success",
                        "message": f"Deleted {distributor} {record_type} week {week_date_str}.",
                    })
                except ValueError:
                    errors.append(f"Invalid date: {week_date_str}")
            context = {
                "title": "Nightwatch — Import",
                "weeks": weeks,
                "import_reports": import_reports,
                "errors": errors,
            }
            return render(request, self.template_name, context)

        # Handle file upload
        uploaded_files = request.FILES.getlist("csv_files")
        if not uploaded_files:
            errors.append("No CSV files uploaded.")
            context = {
                "title": "Nightwatch — Import",
                "weeks": weeks,
                "import_reports": import_reports,
                "errors": errors,
            }
            return render(request, self.template_name, context)

        for uploaded in uploaded_files:
            filename = uploaded.name
            try:
                file_content = uploaded.read().decode("utf-8-sig")
                lines_data, week_date, distributor = parse_csv_file(file_content, filename)
                content_hash = compute_content_hash(lines_data)

                # Determine record_type from filename
                record_type = "delivery"
                if "order" in filename.lower():
                    record_type = "order"
                elif "earnings" in filename.lower():
                    record_type = "sales"

                if record_type == "sales":
                    # Handle Whatnot earnings files
                    result = import_sales_week(
                        distributor=distributor,
                        week_date=week_date,
                        source_file=filename,
                        lines_data=lines_data,
                        content_hash=content_hash,
                    )
                else:
                    # Handle order/delivery files
                    result = import_week(
                        distributor=distributor,
                        week_date=week_date,
                        source_file=filename,
                        lines_data=lines_data,
                        content_hash=content_hash,
                        record_type=record_type,
                    )

                report = {
                    "file": filename,
                    "distributor": distributor,
                    "week_date": week_date.isoformat(),
                    "lines_in": len(lines_data),
                    "status": result["status"],
                    "created": result["created"],
                    "replaced": result["replaced"],
                    "warning": result.get("warning", ""),
                }
                import_reports.append(report)
                logger.info(f"[Nightwatch] Import report: {report}")

            except ValueError as ve:
                errors.append(f"{filename}: {ve}")
                logger.warning(f"[Nightwatch] Parse error for {filename}: {ve}")
            except Exception as e:
                errors.append(f"{filename}: Unexpected error — {e}")
                logger.exception(f"[Nightwatch] Import failed for {filename}")

        weeks = get_all_weeks()
        context = {
            "title": "Nightwatch — Import",
            "weeks": weeks,
            "import_reports": import_reports,
            "errors": errors,
        }
        return render(request, self.template_name, context)


# ---------------------------------------------------------------------------
# Week detail — single-week snapshot
# ---------------------------------------------------------------------------

@method_decorator(staff_member_required, name="dispatch")
@method_decorator(xframe_options_sameorigin, name="dispatch")
class NightwatchWeek(View):
    template_name = "nightwatch/week.html"

    def get(self, request, pk=None):
        _ensure_db_tables()
        weeks = get_all_weeks()

        if pk:
            try:
                week_id = int(pk)
            except (ValueError, TypeError):
                week_id = None
        else:
            week_id = request.GET.get("id")
            try:
                week_id = int(week_id) if week_id else None
            except (ValueError, TypeError):
                week_id = None

        target_week = None
        if week_id:
            for w in weeks:
                if w["id"] == week_id:
                    target_week = w
                    break

        if not target_week:
            context = {
                "title": "Nightwatch — Week",
                "error": "Week not found.",
                "lines": [],
            }
            return render(request, self.template_name, context)

        # Pass record_type to get_week_lines
        lines = get_week_lines(
            target_week["distributor"], 
            date.fromisoformat(target_week["week_date"]),
            target_week.get("record_type", "delivery")
        )

        # Compute summary stats
        total_qty = sum(l["qty"] or 0 for l in lines)
        total_spend = sum(l["total"] or 0 for l in lines)
        total_margin = sum(l["margin"] or 0 for l in lines)

        context = {
            "title": f"Nightwatch — {target_week['distributor'].capitalize()} {target_week['week_date']}",
            "week": target_week,
            "lines": lines,
            "total_qty": total_qty,
            "total_spend": total_spend,
            "total_margin": total_margin,
            "line_count": len(lines),
        }
        return render(request, self.template_name, context)


# ---------------------------------------------------------------------------
# Popular Series — ordered vs sold, over-order flags
# ---------------------------------------------------------------------------

@method_decorator(staff_member_required, name="dispatch")
@method_decorator(xframe_options_sameorigin, name="dispatch")
class NightwatchSeries(View):
    template_name = "nightwatch/series.html"

    def get(self, request):
        _ensure_db_tables()
        
        # Get date range from query parameters or default to last 8 weeks
        start_date = request.GET.get("start_date")
        end_date = request.GET.get("end_date")
        
        if not start_date:
            start_date = (date.today().replace(day=1) - date.today().replace(day=1).weekday()).isoformat()
        if not end_date:
            end_date = date.today().isoformat()
            
        try:
            start_date = date.fromisoformat(start_date)
            end_date = date.fromisoformat(end_date)
        except ValueError:
            # If dates are invalid, use default range
            start_date = (date.today().replace(day=1) - date.today().replace(day=1).weekday())
            end_date = date.today()
            
        series_performance = get_series_performance(start_date, end_date)
        
        context = {
            "title": "Nightwatch — Popular Series",
            "series_performance": series_performance,
            "start_date": start_date.isoformat(),
            "end_date": end_date.isoformat(),
        }
        return render(request, self.template_name, context)


# ---------------------------------------------------------------------------
# Lunar dashboard — trends, deltas, creators
# ---------------------------------------------------------------------------

@method_decorator(staff_member_required, name="dispatch")
@method_decorator(xframe_options_sameorigin, name="dispatch")
class NightwatchLunar(View):
    template_name = "nightwatch/lunar.html"

    def get(self, request):
        _ensure_db_tables()
        trends = get_lunar_trends()

        # Compute week-over-week deltas
        week_summary = trends["week_summary"]
        for i in range(1, len(week_summary)):
            prev = week_summary[i - 1]
            curr = week_summary[i]
            curr["delta_qty"] = (curr["total_qty"] or 0) - (prev["total_qty"] or 0)
            curr["delta_spend"] = round(
                (curr["total_spend"] or 0) - (prev["total_spend"] or 0), 2
            )
            curr["delta_margin"] = round(
                (curr["total_margin"] or 0) - (prev["total_margin"] or 0), 2
            )
        if week_summary:
            week_summary[0]["delta_qty"] = 0
            week_summary[0]["delta_spend"] = 0.0
            week_summary[0]["delta_margin"] = 0.0

        context = {
            "title": "Nightwatch — Lunar Dashboard",
            "week_summary": week_summary,
            "creator_trends": trends["creator_trends"],
        }
        return render(request, self.template_name, context)


# ---------------------------------------------------------------------------
# Penguin dashboard — trends, deltas, creators
# ---------------------------------------------------------------------------

@method_decorator(staff_member_required, name="dispatch")
@method_decorator(xframe_options_sameorigin, name="dispatch")
class NightwatchPenguin(View):
    template_name = "nightwatch/penguin.html"

    def get(self, request):
        _ensure_db_tables()
        trends = get_penguin_trends()

        # Compute week-over-week deltas
        week_summary = trends["week_summary"]
        for i in range(1, len(week_summary)):
            prev = week_summary[i - 1]
            curr = week_summary[i]
            curr["delta_qty"] = (curr["total_qty"] or 0) - (prev["total_qty"] or 0)
        if week_summary:
            week_summary[0]["delta_qty"] = 0

        context = {
            "title": "Nightwatch — Penguin Dashboard",
            "week_summary": week_summary,
            "creator_trends": trends["creator_trends"],
        }
        return render(request, self.template_name, context)


# ---------------------------------------------------------------------------
# Overlap — cross-distributor
# ---------------------------------------------------------------------------

@method_decorator(staff_member_required, name="dispatch")
@method_decorator(xframe_options_sameorigin, name="dispatch")
class NightwatchOverlap(View):
    template_name = "nightwatch/overlap.html"

    def get(self, request):
        _ensure_db_tables()
        overlap = get_overlap()

        # Deduplicate: group by (pub_prefix, variant_suffix) and sum quantities
        from collections import OrderedDict

        grouped = OrderedDict()
        for row in overlap:
            key = (row["pub_prefix"], row["variant_suffix"])
            if key not in grouped:
                grouped[key] = {
                    "pub_prefix": row["pub_prefix"],
                    "variant_suffix": row["variant_suffix"],
                    "lunar_title": row["lunar_title"],
                    "penguin_title": row["penguin_title"],
                    "lunar_qty": 0,
                    "penguin_qty": 0,
                    "lunar_weeks": set(),
                    "penguin_weeks": set(),
                }
            grouped[key]["lunar_qty"] += row["lunar_qty"] or 0
            grouped[key]["penguin_qty"] += row["penguin_qty"] or 0
            if row["lunar_week"]:
                grouped[key]["lunar_weeks"].add(row["lunar_week"])
            if row["penguin_week"]:
                grouped[key]["penguin_weeks"].add(row["penguin_week"])

        overlap_list = []
        for g in grouped.values():
            g["lunar_weeks"] = sorted(g["lunar_weeks"])
            g["penguin_weeks"] = sorted(g["penguin_weeks"])
            overlap_list.append(g)

        overlap_list.sort(key=lambda x: x["lunar_title"].lower())

        context = {
            "title": "Nightwatch — Cross-Distributor Overlap",
            "overlap": overlap_list,
            "total_overlaps": len(overlap_list),
        }
        return render(request, self.template_name, context)
