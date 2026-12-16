"""
Fusion App Core Module
======================

This module contains the main application logic for the Fusion app.
"""

import re
from datetime import datetime
from django.utils.decorators import method_decorator
from django.views import View
from django.views.decorators.clickjacking import xframe_options_sameorigin
from django.shortcuts import render


def get_context_data(**kwargs):
    """Provide context data for templates."""
    context = {
        'app_name': 'fusion',
        'title': 'Fusion App',
    }
    context.update(kwargs)
    return context


def process_fusion_data(data):
    """
    Process fusion-related data based on mode.
    
    Args:
        data: Input data containing 'input' and 'mode'
        
    Returns:
        Processed data structure
    """
    input_text = data.get('input', '')
    mode = data.get('mode', 'pack')
    
    # Split the input into lines
    ipn_lines = [line.strip() for line in input_text.split('\n') if line.strip()]
    
    result = {
        'processed': True,
        'data': data,
        'fusion_app': 'active',
        'mode': mode,
        'ipn_count': len(ipn_lines),
        'ipns': ipn_lines
    }
    
    # Handle PACK logic when in pack mode
    print(f"DEBUG: Processing {len(ipn_lines)} IPNs in mode '{mode}'")
    if mode == 'pack' and ipn_lines:
        processed_pack = process_pack_logic(ipn_lines)
        print(f"DEBUG: Processed pack result: {processed_pack}")
        
        # Add the processed pack data to result
        result['processed_pack'] = processed_pack
    
    return result


def process_pack_logic(ipn_list):
    """
    Process IPN list for 'pack' mode.
    
    Args:
        ipn_list: List of IPNs
        
    Returns:
        Dictionary with processing results
    """
    # Implementation details go here
    print(f"Processing pack logic for {len(ipn_list)} items")
    return {
        "status": "success",
        "processed_items": len(ipn_list),
        "ipn_list": ipn_list,
    }


def extract_variant_info(ipn):
    """
    Extract variant information from IPN.
    
    Args:
        ipn: Input IPN string
        
    Returns:
        Tuple of (base_ipn, variant_letter) or (ipn, None)
    """
    # Pattern to match variants like -001B, -002C etc
    pattern = r'-(\w+)$'
    match = re.search(pattern, ipn)
    
    if match:
        variant_letter = match.group(1)
        
        # Check if it's a valid letter that could be a cover variant 
        if len(variant_letter) == 1 and variant_letter.isalpha() and variant_letter.upper() != 'A':
            base_ipn = ipn[:-len(variant_letter)]
            return (base_ipn, variant_letter)
    
    # No variant found
    return (ipn, None)


@method_decorator(xframe_options_sameorigin, name="dispatch")
class Fusion(View):
    """Fusion App - Main view class for handling requests"""

    def get(self, request):
        """Handle GET requests."""
        context = get_context_data()
        return render(request, 'fusion/index.html', context)

    def post(self, request):
        """Handle POST requests."""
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