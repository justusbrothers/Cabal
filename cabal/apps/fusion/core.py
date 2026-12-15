"""
Fusion App Core Module
======================

This module contains the main application logic for the Fusion app.
"""

# Don't import BaseApp directly to avoid circular imports
# Instead, we'll make a simple class that can be used by views


class FusionApp:
    """Main Fusion application class."""
    
    def __init__(self, *args, **kwargs):
        self.name = "fusion"
        
    def get_context_data(self, **kwargs):
        """Provide context data for templates."""
        context = {
            'app_name': self.name,
            'title': 'Fusion App',
        }
        context.update(kwargs)
        return context