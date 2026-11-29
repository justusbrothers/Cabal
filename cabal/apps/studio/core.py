# /plugins/Cabal/cabal/apps/studio/core.py

from django.views.generic import TemplateView


class Studio(TemplateView):
    """View for managing Whatnot show guests via VDO.Ninja."""

    template_name = "studio/studio.html"
