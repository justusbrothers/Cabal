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
    
    # Handle SERIES logic when in series mode
    if mode == 'series' and ipn_lines:
        series_results = process_series_packs(ipn_lines)
        print(f"DEBUG: Processed series results: {len(series_results)} items")
        result['series_processed'] = series_results
    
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


def parse_series_pack(ipn):
    """
    Parse a series pack IPN and extract components.
    
    Args:
        ipn: Input IPN string in format like CB_MAR_MIDNIGHTSPIDER-SERIES-001-002B-003C
        
    Returns:
        Dictionary with parsed information or None if not a valid series pack
    """
    # Pattern to match the SERIES format
    pattern = r'^(.+)-SERIES-(.+)$'
    match = re.search(pattern, ipn)
    
    if not match:
        return None
    
    base_ipn = match.group(1)
    issue_part = match.group(2)
    
    # Split the issue part into individual issues
    issues = []
    issue_parts = issue_part.split('-')
    
    for issue_str in issue_parts:
        # Extract issue number and cover letter (if present)
        # Format is like "001" or "002B"
        if len(issue_str) >= 3:  # Must have at least 3 characters for issue number
            # Try to find the cover letter (last character should be a letter)
            if issue_str[-1].isalpha() and issue_str[-1].upper() != 'A':
                issue_number = issue_str[:-1]
                cover_letter = issue_str[-1]
            else:
                # Default to cover A
                issue_number = issue_str
                cover_letter = 'A'
        
            issues.append({
                'issue_number': issue_number,
                'cover_letter': cover_letter
            })
    
    return {
        'raw_ipn': ipn,
        'base_ipn': base_ipn,
        'issues': issues,
        'total_issues': len(issues)
    }


def generate_series_bundle_description(series_data):
    """
    Generate a human-readable description for a series bundle.
    
    Args:
        series_data: Dictionary from parse_series_pack() function
        
    Returns:
        String with formatted description
    """
    if not series_data or 'issues' not in series_data:
        return "Invalid series data"
    
    base_ipn = series_data['base_ipn']
    issues = series_data['issues']
    
    # Extract the title part from base IPN
    # This handles cases like CB_MAR_MIDNIGHTSPIDER (from Syncroth)
    title_parts = base_ipn.split('_')
    if len(title_parts) > 2:
        # Assume it's in format like CB_MAR_MIDNIGHTSPIDER 
        title = ' '.join([part.capitalize() for part in title_parts[2:]]).replace('Spider', 'Spider-')
    else:
        title = base_ipn
    
    # Build list of components
    components = []
    for issue_info in issues:
        issue_num = issue_info['issue_number']
        cover_letter = issue_info['cover_letter']
        components.append(f"• {title} #{issue_num} (Cover {cover_letter})")
    
    # Create the description
    desc_lines = [
        f"This bundle includes:",
        ""
    ]
    
    desc_lines.extend(components)
    desc_lines.append("")
    desc_lines.append(f"Bundle ID: {series_data['raw_ipn']}")
    
    return "\n".join(desc_lines)


def generate_series_bundle_name(series_data):
    """
    Generate a human-readable name for the series bundle.
    
    Args:
        series_data: Dictionary from parse_series_pack() function
        
    Returns:
        String with formatted bundle name
    """
    if not series_data or 'issues' not in series_data:
        return "Invalid Series Bundle"
    
    base_ipn = series_data['base_ipn']
    issues = series_data['issues']
    
    # Extract the title part from base IPN
    title_parts = base_ipn.split('_')
    if len(title_parts) > 2:
        # Assume it's in format like CB_MAR_MIDNIGHTSPIDER 
        title = ' '.join([part.capitalize() for part in title_parts[2:]]).replace('Spider', 'Spider-')
    else:
        title = base_ipn
    
    # Build the issue list as a string
    issue_list = []
    for issue_info in issues:
        issue_num = issue_info['issue_number']
        cover_letter = issue_info['cover_letter']
        issue_list.append(f"{issue_num}{cover_letter}")
    
    issues_str = ','.join(issue_list)
    return f"{title} Series Bundle - Issues {issues_str}"


def process_series_packs(ipn_list):
    """
    Process IPN list for 'series' mode.
    
    Args:
        ipn_list: List of IPNs
        
    Returns:
        Dictionary with processing results including series pack data
    """
    print(f"Processing series packs for {len(ipn_list)} items")
    series_results = []
    
    # Process each IPN in the list
    for ipn in ipn_list:
        result = parse_series_pack(ipn)
        if result:
            # This is a valid series pack
            bundle_name = generate_series_bundle_name(result)
            description = generate_series_bundle_description(result)
            
            series_results.append({
                'ipn': ipn,
                'bundle_name': bundle_name,
                'description': description,
                'base_ipn': result['base_ipn'],
                'issues': result['issues'],
                'total_issues': result['total_issues']
            })
    
    return series_results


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