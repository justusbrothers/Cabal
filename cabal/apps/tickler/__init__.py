# /plugins/Cabal/cabal/apps/tickler/__init__.py

PLUGIN_VERSION = "0.1.1"

"""
Tickler app for processing shipment data.

This app extracts the massager logic from convergence and provides a dedicated
web application for handling shipment CSV processing.
"""

# Import classes after defining the version to prevent circular imports
from .core import Tickler

# Make sure the app can be imported properly
__all__ = ["Tickler"]