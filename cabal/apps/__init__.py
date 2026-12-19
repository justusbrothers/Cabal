# /opt/inventree/plugins/Cabal/cabal/apps/__init__.py

from .avisia import Avisia, clear_customers, get_customers, upload_customers
from .cerebro import Cerebro, generate_excel
from .convergence import Convergence, assemble, quantify_skipped
from .dewey import Dewey
from .fusion import Fusion
from .forge import Forge
from .nexus import AttachPartImage, Nexus
from .nightwatch import (
    NightwatchHub,
    NightwatchImport,
    NightwatchLunar,
    NightwatchOverlap,
    NightwatchPenguin,
    NightwatchWeek,
    NightwatchSeries,
)
from .oracle import Oracle
from .quantify import Quantify
from .spectacle import Spectacle
from .studio import Studio
from .syncroth import Syncroth, WeeklyReportPDFView
from .tickler import Tickler
from .vanguard import LookupPacksApiView, LookupSinceApiView, Vanguard

__all__ = [
    "AttachPartImage",
    "Avisia",
    "Cerebro",
    "Convergence",
    "assemble",
    "quantify_skipped",
    "clear_customers",
    "Dewey",
    "Fusion",
    "Forge",
    "get_customers",
    "LookupPacksApiView",
    "LookupSinceApiView",
    "Nexus",
    "NightwatchHub",
    "NightwatchImport",
    "NightwatchLunar",
    "NightwatchOverlap",
    "NightwatchPenguin",
    "NightwatchSeries",
    "NightwatchWeek",
    "Oracle",
    "Quantify",
    "Spectacle",
    "Studio",
    "Syncroth",
    "Tickler",
    "upload_customers",
    "Vanguard",
    "WeeklyReportPDFView",
    "generate_excel",
]