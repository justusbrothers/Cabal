# /plugins/Cabal/cabal/apps/nightwatch/views.py

"""Nightwatch — Django views for hub, import, week detail, dashboards, and overlap."""

import logging
from datetime import date

from django.contrib.admin.views.decorators import staff_member_required
from django.contrib.auth.decorators import login_required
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
    purge_all,
)
from .parsers import compute_content_hash, parse_csv_file

logger = logging.getLogger("Nightwatch")


# ---------------------------------------------------------------------------
# Hub — overview of all weeks
# ---------------------------------------------------------------------------

@method_decorator(staff_member_required, name="dispatch")
class NightwatchHub(View):
    template_name = "nightwatch/nightwatch.html"

    @method_decorator(xframe_options_sameorigin)
    def dispatch(self, *args, **kwargs):
        return super().dispatch(*args, **kwargs)

    def get(self, request):
        _ensure_db_tables()
        weeks = get_all_weeks()

        # Split by distributor for display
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
class NightwatchImport(View):
    template_name = "nightwatch/import.html"

    @method_decorator(xframe_options_sameorigin)
    def dispatch(self, *args, **kwargs):
        return super().dispatch(*args, **kwargs)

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
            if distributor and week_date_str:
                try:
                    wd = date.fromisoformat(week_date_str)
                    delete_week(distributor, wd)
                    weeks = get_all_weeks()
                    import_reports.append({
                        "status": "success",
                        "message": f"Deleted {distributor} week {week_date_str}.",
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