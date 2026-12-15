"""
Fusion App Views
================

This module contains the view classes for the Fusion app.
"""

from django.shortcuts import render
from .core import get_context_data


def fusion_view(request):
    """Function-based view for the main fusion URL."""
    context = get_context_data()
    return render(request, 'fusion/index.html', context)