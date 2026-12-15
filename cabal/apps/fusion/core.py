"""
Fusion App Core Module
======================

This module contains the main application logic for the Fusion app.
"""

import re
from datetime import datetime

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
        result.update(processed_pack)
    else:
        print("DEBUG: Not processing pack logic")
        
    # Add some basic processing based on mode for demonstration
    if mode == 'series':
        result['processing_notes'] = 'Series mode selected - would process as series items'
    else:
        result['processing_notes'] = 'Pack mode selected - processing pack notation and components'
        
    return result


def process_pack_logic(ipn_lines):
    """
    Process IPN lines to create PACK notation similar to Syncroth.
    
    Args:
        ipn_lines: List of IPNs from the form input
        
    Returns:
        Dictionary with pack processing results
    """
    # Group by base IPN (everything before the last dash)
    ipn_groups = {}
    
    for ipn in ipn_lines:
        # Extract base part and variant letter
        base_ipn, variant_letter = extract_pack_components(ipn)
        
        if base_ipn not in ipn_groups:
            ipn_groups[base_ipn] = []
            
        if variant_letter:
            ipn_groups[base_ipn].append(variant_letter)
    
    # Create pack notation for each group
    packs = []
    for base_ipn, variants in ipn_groups.items():
        # Sort variants alphabetically 
        sorted_variants = sorted(set(variants))
        
        # Create pack notation like CB_DC_BATMAN_V4-016-PACKABCEF
        if len(sorted_variants) > 1:
            pack_notation = f"{base_ipn}-PACK{''.join(sorted_variants)}"
            packs.append({
                'original_base': base_ipn,
                'variants': sorted_variants,
                'pack_notation': pack_notation,
                'component_count': len(sorted_variants)
            })
    
    return {
        'packs_processed': packs,
        'total_packs': len(packs)
    }


def extract_pack_components(ipn):
    """
    Extract base IPN and variant letter from an IPN.
    
    Args:
        ipn: Input IPN string
        
    Returns:
        tuple of (base_ipn, variant_letter) or (ipn, None) if no variant
    """
    # Handle case where it's already a pack notation like CB_DC_BATMAN_V4-016-PACKABCEF
    if '-PACK' in ipn.upper():
        parts = ipn.rsplit('-', 1)
        if len(parts) == 2 and 'PACK' in parts[1].upper():
            return (parts[0], None)
    
    # Handle variant notation like CB_DC_BATMAN_V4-016B, CB_DC_BATMAN_V4-016C
    # Extract the base part and check for suffixes A-Z
    match = re.search(r'([A-Z]+)$', ipn)  # Look for letters at end (like B, C, etc.)
    
    if match:
        variant_letter = match.group(1)
        
        # Check if it's a valid letter that could be a cover variant 
        if len(variant_letter) == 1 and variant_letter.isalpha() and variant_letter.upper() != 'A':
            base_ipn = ipn[:-len(variant_letter)]
            return (base_ipn, variant_letter)
    
    # No variant found
    return (ipn, None)