"""
Tickler app views.

This file contains the Django views for the Tickler web application.
"""

from django.shortcuts import render
from django.http import HttpResponse
from django.views.decorators.csrf import csrf_exempt
from django.utils.decorators import method_decorator
import json

def index(request):
    """Main index view for the Tickler app."""
    return render(request, 'tickler/tickler.html')

@csrf_exempt
def process_zip(request):
    """Handle ZIP file processing."""
    if request.method == "POST":
        # Process the uploaded ZIP file here
        return HttpResponse("ZIP processing complete")
    else:
        return HttpResponse("Method not allowed", status=405)