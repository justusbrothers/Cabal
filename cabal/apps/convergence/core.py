# /plugins/Cabal/cabal/apps/convergence/core.py
"""Convergence — Sunday Show Prep as a web app.

Upload a zip of shipment CSVs + the Comic Geeks sub-pulls CSV, hit ASSEMBLE,
and get back a results zip (category workbooks, filtered sub-orders workbook,
combined syncroth IPN list, Whatnot upload CSV, and reports).
"""

import json
import urllib.parse

from django.contrib.admin.views.decorators import staff_member_required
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

    # Get step selection parameters
    massager_enabled = request.POST.get("massager_enabled", "true").lower() == "true"
    subpulls_enabled = request.POST.get("subpulls_enabled", "true").lower() == "true"
    syncroth_enabled = request.POST.get("syncroth_enabled", "true").lower() == "true"

    try:
        zip_bytes, summary = run_pipeline(upload.read(), show_date, massager_enabled, subpulls_enabled, syncroth_enabled)
    except PipelineError as exc:
        logger.warning("convergence pipeline failed: %s", exc)
        return JsonResponse({"error": str(exc)}, status=422)
    except Exception:
        logger.exception("convergence pipeline crashed")
        return JsonResponse(
            {"error": "internal error — check the server logs"}, status=500
        )

    response = HttpResponse(zip_bytes, content_type="application/zip")
    filename = f"{summary['show_date']}-convergence-results.zip"
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    response["X-Convergence-Summary"] = urllib.parse.quote(json.dumps(summary))
    return response


@staff_member_required
def quantify_skipped(request):
    """POST JSON {items: [{ipn, qty}]} -> hand skipped IPNs to Quantify.

    Builds an 'IPN,stock_qty' CSV and runs the Quantify engine in-process so
    stock can be fixed straight from the Convergence zero-stock modal.
    """
    if request.method != "POST":
        return JsonResponse({"error": "POST required"}, status=405)

    try:
        payload = json.loads(request.body.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return JsonResponse({"error": "invalid JSON body"}, status=400)

    items = payload.get("items") or []
    if not isinstance(items, list) or not items:
        return JsonResponse({"error": "no items provided"}, status=400)

    lines = ["IPN,stock_qty"]
    for item in items:
        ipn = str(item.get("ipn") or "").strip()
        qty = item.get("qty")
        if not ipn:
            continue
        try:
            qty_int = int(qty)
        except (TypeError, ValueError):
            return JsonResponse(
                {"error": f"invalid quantity for IPN '{ipn}'"}, status=400
            )
        lines.append(f"{ipn},{qty_int}")

    if len(lines) == 1:
        return JsonResponse({"error": "no valid items provided"}, status=400)

    from ..quantify import run_quantify

    try:
        result = run_quantify("\n".join(lines), dry_run=False)
    except ValueError as exc:
        return JsonResponse({"error": str(exc)}, status=422)
    except Exception:
        logger.exception("quantify_skipped crashed")
        return JsonResponse(
            {"error": "internal error — check the server logs"}, status=500
        )

    return JsonResponse(result)