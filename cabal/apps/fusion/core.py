"""
Fusion App Core Module
======================

This module contains the main application logic for the Fusion app.
"""

from cabal.core import BaseApp


class FusionApp(BaseApp):
    """Main Fusion application class."""
    
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.name = "fusion"
        
    def setup_routes(self):
        """Setup URL routes for the fusion app."""
        from . import views
        return [
            # Add your URL patterns here
            # Example: (r'/fusion/', views.FusionView),
        ]
        
    def get_context_data(self, **kwargs):
        """Provide context data for templates."""
        context = super().get_context_data(**kwargs)
        context.update({
            'app_name': self.name,
            'title': 'Fusion App',
        })
        return context