# /plugins/Cabal/cabal/apps.py

from django.apps import AppConfig


class CabalConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "cabal"
    label = "cabal"

    def ready(self):
        # Import webhook app when the application starts
        try:
            from .apps.webhook import apps as webhook_app
        except ImportError:
            pass  # Webhook app might not exist or be properly configured