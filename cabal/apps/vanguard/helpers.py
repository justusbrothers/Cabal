# /plugins/Cabal/cabal/apps/vanguard/helpers.py

from .formatting import FormattingMixin
from .listings import ListingsMixin
from .pricing import PricingMixin


class VanguardParser(ListingsMixin, FormattingMixin, PricingMixin):
    """Utility class for handling InvenTree lookups and parsing text inputs."""
