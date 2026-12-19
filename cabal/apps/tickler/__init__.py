"""
Tickler app for processing shipment data.

This app extracts the massager logic from convergence and provides a dedicated
web application for handling shipment CSV processing.
"""

# Define the plugin version first to avoid circular import issues
PLUGIN_VERSION = "0.1.0"

# Import classes after defining the version to prevent circular imports
from .core import Tickler

# Make sure the app can be imported properly
__all__ = ["Tickler", "PLUGIN_VERSION"]