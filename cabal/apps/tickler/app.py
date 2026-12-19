"""
Tickler app for InvenTree plugin.

This app handles scheduling and reminder functionality for comic orders and inventory management.
"""

from django.apps import AppConfig


class TicklerConfig(AppConfig):
    """Configuration for the tickler app."""
    
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'cabal.apps.tickler'
    label = 'tickler'
    verbose_name = 'Tickler App'