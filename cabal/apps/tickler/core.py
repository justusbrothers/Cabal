"""
Core functionality for the Tickler app.

This module contains the main logic for scheduling and reminder functionality
related to comic orders and inventory management.
"""

from plugin import InvenTreePlugin
from plugin.mixins import UrlsMixin, SettingsMixin

from .. import PLUGIN_VERSION
from .urls import urlpatterns


class Tickler(UrlsMixin, InvenTreePlugin):
    """Main Tickler plugin class."""
    
    TITLE = "Tickler"
    NAME = "tickler"
    SLUG = "tickler"
    DESCRIPTION = "Scheduling and reminder functionality for comic orders"
    VERSION = PLUGIN_VERSION
    AUTHOR = "JustUs Brothers"
    WEBSITE = "https://justusbrothers.shop"
    LICENSE = "MIT"
    
    def setup_urls(self):
        """Return URL patterns for the tickler app."""
        return urlpatterns
    
    def get_settings(self):
        """Return settings for the tickler app."""
        return {
            'tickler_enabled': {
                'name': 'Tickler Enabled',
                'description': 'Enable or disable the tickler functionality',
                'default': True,
                'type': 'boolean'
            },
            'default_reminder_days': {
                'name': 'Default Reminder Days',
                'description': 'Number of days before a task to send reminder',
                'default': 3,
                'type': 'integer'
            }
        }