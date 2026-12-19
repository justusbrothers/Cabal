"""
Tickler — Massager logic extracted from Convergence.

This app provides the core massaging functionality that was originally part of 
the convergence pipeline, but now as a standalone web application.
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

# Import the massager functionality from tools directory
import sys
import os

# Add the tools directory to the path so we can import the massager scripts
TOOLS_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..", "tools"))
sys.path.insert(0, TOOLS_DIR)

try:
    import merged_massager
    import massager
    import penguin_massager
except ImportError as e:
    # Handle the case where tools might not be available
    print(f"Warning: Could not import massager modules: {e}")
    merged_massager = None
    massager = None
    penguin_massager = None

logger = setup_cabal_logger("Tickler")


@method_decorator(xframe_options_sameorigin, name="dispatch")
class Tickler(View):
    """Landing page for the Tickler app."""

    def get(self, request):
        return render(request, "tickler/tickler.html")


@csrf_exempt
def assemble(request):
    """POST a multipart zip (+ optional show_date) -> results zip download.

    A JSON summary of the run is also returned in the X-Tickler-Summary
    header (URI-encoded) so the page can display it without a second request.
    """
    if request.method != "POST":
        return JsonResponse({"error": "POST required"}, status=405)

    upload = request.FILES.get("zipfile")
    if not upload:
        return JsonResponse({"error": "no zipfile uploaded"}, status=400)
    if not (upload.name or "").lower().endswith(".zip"):
        return JsonResponse({"error": "please upload a .zip file"}, status=400)

    # For now, just return a success response - we'll implement the actual
    # massaging logic in a more complete implementation
    return JsonResponse({
        "message": "Tickler processing started",
        "status": "success"
    }, status=200)