"""
Fusion App Views
================

This module contains the view classes for the Fusion app.
"""

from django.views.generic import View
from django.shortcuts import render
from .core import get_context_data, process_fusion_data


class Fusion(View):
    """Class-based view for the fusion app."""
    
    def get(self, request):
        """Handle GET requests - show the form."""
        print("DEBUG: GET request to Fusion")
        context = get_context_data()
        return render(request, 'fusion/index.html', context)
    
    def post(self, request):
        """Handle POST requests - process the data."""
        print("DEBUG: POST request to Fusion")  
        
        # Get form data
        ipn_input = request.POST.get('ipn_input', '')
        processing_mode = request.POST.get('processing_mode', 'pack')  # default to pack
        
        print(f"DEBUG: Processing mode is '{processing_mode}'")
        print(f"DEBUG: IPN input length: {len(ipn_input)}")
        
        if not ipn_input.strip():
            print("DEBUG: No IPN input provided!")
            
        try:
            # Process the input data
            result = process_fusion_data({
                'input': ipn_input,
                'mode': processing_mode,
            })
            
            print(f"DEBUG: Result from process_fusion_data:")
            print(result)
            
            context = get_context_data(
                result=result,
                mode=processing_mode,
                ipn_input=ipn_input
            )
            
            # Make sure we're showing results properly by explicitly checking the structure
            if 'packs_processed' in result:
                print(f"DEBUG: Found packs_processed with {len(result['packs_processed'])} items")
            else:
                print("DEBUG: No packs_processed found in result")

            return render(request, 'fusion/index.html', context)
        except Exception as e:
            print(f"ERROR in Fusion POST: {e}")
            import traceback
            traceback.print_exc()
            # Even if there's an error, show the form so user can try again
            context = get_context_data()
            return render(request, 'fusion/index.html', context)