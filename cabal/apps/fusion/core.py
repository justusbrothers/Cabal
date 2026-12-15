"""
Fusion App Core Module
======================

This module contains the main application logic for the Fusion app.
"""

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
    
    # Add some basic processing based on mode for demonstration
    if mode == 'series':
        result['processing_notes'] = 'Series mode selected - would process as series items'
    else:
        result['processing_notes'] = 'Pack mode selected - would process pack notation like Syncroth does'
        
    return result