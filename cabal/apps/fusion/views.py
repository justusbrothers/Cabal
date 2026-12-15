"""
Fusion App Views
================

This module contains the view functions for the Fusion app.
"""

from django.shortcuts import render
from .core import get_context_data, process_fusion_data


def fusion_view(request):
    """Function-based view for the main fusion URL."""
    if request.method == 'POST':
        # Get form data
        ipn_input = request.POST.get('ipn_input', '')
        processing_mode = request.POST.get('processing_mode', 'pack')  # default to pack
        
        # Process the input data
        result = process_fusion_data({
            'input': ipn_input,
            'mode': processing_mode,
        })
        
        context = get_context_data(
            result=result,
            mode=processing_mode,
            ipn_input=ipn_input
        )
        return render(request, 'fusion/index.html', context)
    
    # GET request - show the form
    context = get_context_data()
    return render(request, 'fusion/index.html', context)