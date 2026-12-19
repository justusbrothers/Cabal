"""
Tickler app for processing shipment data.

This app extracts the massager logic from convergence and provides a dedicated
web application for handling shipment CSV processing.
"""

# Import all necessary classes to make them available when importing the app
from .core import Tickler

# Define the plugin version
PLUGIN_VERSION = "0.1.0"

# Make sure the app can be imported properly
__all__ = ["Tickler", "PLUGIN_VERSION"]