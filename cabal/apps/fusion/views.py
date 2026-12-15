"""
Fusion App Views
================

This module contains the view classes for the Fusion app.
"""

from django.shortcuts import render
from cabal.views import BaseView
from .core import FusionApp


class FusionView(BaseView):
    """Main view for the fusion app."""
    
    def get(self, request):
        """Handle GET requests."""
        # Create app instance and get context data  
        app = FusionApp()
        context = app.get_context_data()
        return self.render_template('fusion/index.html', context)
        
    def post(self, request):
        """Handle POST requests."""
        # Process form data or API calls
        app = FusionApp()
        context = app.get_context_data()
        return self.render_template('fusion/index.html', context)