"""
Fusion App Views
================

This module contains the view classes for the Fusion app.
"""

from django.shortcuts import render
from cabal.views import BaseView


class FusionView(BaseView):
    """Main view for the fusion app."""
    
    def get(self, request):
        """Handle GET requests."""
        context = self.get_context_data()
        return self.render_template('fusion/index.html', context)
        
    def post(self, request):
        """Handle POST requests."""
        # Process form data or API calls
        context = self.get_context_data()
        return self.render_template('fusion/index.html', context)