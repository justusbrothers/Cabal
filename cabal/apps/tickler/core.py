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

    try:
        # Create a temporary directory to extract the zip
        import tempfile
        import shutil
        
        # Create temporary directory
        temp_dir = tempfile.mkdtemp()
        
        # Save uploaded zip to temp directory
        zip_path = os.path.join(temp_dir, "upload.zip")
        with open(zip_path, 'wb+') as destination:
            for chunk in upload.chunks():
                destination.write(chunk)
        
        # Extract zip file
        import zipfile
        with zipfile.ZipFile(zip_path, 'r') as zip_ref:
            zip_ref.extractall(temp_dir)
        
        # Get show_date from request or use today
        show_date = request.POST.get('show_date')
        
        # Process the shipment data using our massager functions
        try:
            # Import the massager functionality
            import merged_massager
            
            # Run the massaging process
            result_summary = merged_massager.process_shipment_data(temp_dir, show_date)
            
            # Clean up temporary directory
            shutil.rmtree(temp_dir)
            
            # Return success response with summary
            return JsonResponse({
                "message": "Tickler processing completed successfully",
                "status": "success",
                "summary": result_summary
            }, status=200)
            
        except Exception as e:
            # Clean up on error
            shutil.rmtree(temp_dir)
            raise e
        
    except Exception as e:
        logger.error(f"Tickler processing failed: {e}")
        return JsonResponse({"error": f"Processing failed: {str(e)}"}, status=500)