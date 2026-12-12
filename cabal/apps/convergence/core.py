# /plugins/Cabal/cabal/apps/convergence/core.py
"""Convergence — Sunday Show Prep as a web app.

Upload a zip of shipment CSVs + the Comic Geeks sub-pulls CSV, hit ASSEMBLE,
and get back a results zip (category workbooks, filtered sub-orders workbook,
combined syncroth IPN list, Whatnot upload CSV, and reports).
"""

import json
import urllib.parse

from django.http import HttpResponse, JsonResponse
from django.shortcuts import render
from django.utils.decorators import method_decorator
from django.views.decorators.clickjacking import xframe_options_sameorigin
from django.views.decorators.csrf import csrf_exempt
from django.views.generic import View

from cabal.logging_setup import setup_cabal_logger

from .pipeline import PipelineError, run_pipeline

logger = setup_cabal_logger("Convergence")


@method_decorator(xframe_options_sameorigin, name="dispatch")
class Convergence(View):
    """Landing page for the Convergence app."""

    def get(self, request):
        return render(request, "convergence/convergence.html")


@csrf_exempt
def assemble(request):
    """POST a multipart zip (+ optional show_date) -> results zip download.

    A JSON summary of the run is also returned in the X-Convergence-Summary
    header (URI-encoded) so the page can display it without a second request.
    """
    if request.method != "POST":
        return JsonResponse({"error": "POST required"}, status=405)

    upload = request.FILES.get("zipfile")
    if not upload:
        return JsonResponse({"error": "no zipfile uploaded"}, status=400)
    if not (upload.name or "").lower().endswith(".zip"):
        return JsonResponse({"error": "please upload a .zip file"}, status=400)

    show_date = (request.POST.get("show_date") or "").strip() or None

    try:
        zip_bytes, summary = run_pipeline(upload.read(), show_date)
    except PipelineError as exc:
        logger.warning("convergence pipeline failed: %s", exc)
        return JsonResponse({"error": str(exc)}, status=422)
    except Exception:
        logger.exception("convergence pipeline crashed")
        return JsonResponse(
            {"error": "internal error — check the server logs"}, status=500
        )

    response = HttpResponse(zip_bytes, content_type="application/zip")
    filename = f"convergence_{summary['show_date']}_results.zip"
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    response["X-Convergence-Summary"] = urllib.parse.quote(json.dumps(summary))
    return response