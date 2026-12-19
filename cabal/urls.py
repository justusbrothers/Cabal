"""
URL patterns for the Cabal plugin.
"""

from django.urls import path
from django.views.generic import TemplateView

# Import all apps from the apps package
from .apps import (
    AttachPartImage,
    # Avisia
    Avisia,
    get_customers,
    clear_customers,
    upload_customers,
    # Cerebro
    Cerebro,
    generate_excel,
    # Convergence
    Convergence,
    assemble,
    quantify_skipped,
    # Dewey
    Dewey,
    # Forge
    Forge,
    # Fusion
    Fusion,
    # Nexus
    Nexus,
    # Tickler
    Tickler,
    # Nightwatch
    NightwatchHub,
    NightwatchImport,
    NightwatchLunar,
    NightwatchOverlap,
    NightwatchPenguin,
    NightwatchSeries,
    NightwatchWeek,
    # Oracle
    Oracle,
    # Quantify
    Quantify,
    # Spectacle
    Spectacle,
    # Studio
    Studio,
    # Syncroth
    Syncroth,
    WeeklyReportPDFView,
    # Vanguard
    Vanguard,
    LookupPacksApiView,
    LookupSinceApiView,
    # Tickler
    Tickler,
)

urlpatterns = [
    path("", TemplateView.as_view(template_name="cabal/cabal.html"), name="portal"),
    path("attach-image/", AttachPartImage.as_view(), name="attach-image"),

    # Avisia
    path("avisia/", Avisia.as_view(), name="avisia"),
    path("api/avisia/customers/", get_customers, name="avisia-get-customers"),
    path("api/avisia/customers/clear/", clear_customers, name="avisia-clear-customers"),
    path("api/avisia/customers/upload/", upload_customers, name="avisia-upload-customers"),
    
    # Cerebro
    path("cerebro/", Cerebro, name="cerebro"),
    path("cerebro/generate-excel/", generate_excel, name="generate_excel"),
    
    # Convergence
    path("convergence/", Convergence.as_view(), name="convergence"),
    path("convergence/assemble/", assemble, name="assemble"),
    path("convergence/quantify-skipped/", quantify_skipped, name="quantify_skipped"),
    
    # Tickler
    path("tickler/", Tickler.as_view(), name="tickler"),
    
    # Dewey
    path("dewey/", Dewey.as_view(), name="dewey"),
    
    # Forge
    path("forge/", Forge, name="forge"),

    # Fusion
    path("fusion/", Fusion.as_view(), name="fusion"),
    
    # Nexus
    path("nexus/", Nexus.as_view(), name="nexus"),
    
    # Nightwatch
    path("nightwatch/", NightwatchHub.as_view(), name="nightwatch"),
    path("nightwatch/import/", NightwatchImport.as_view(), name="nightwatch-import"),
    path("nightwatch/lunar/", NightwatchLunar.as_view(), name="nightwatch-lunar"),
    path("nightwatch/overlap/", NightwatchOverlap.as_view(), name="nightwatch-overlap"),
    path("nightwatch/penguin/", NightwatchPenguin.as_view(), name="nightwatch-penguin"),
    path("nightwatch/series/", NightwatchSeries.as_view(), name="nightwatch-series"),
    path("nightwatch/week/", NightwatchWeek.as_view(), name="nightwatch-week"),
    
    # Oracle
    path("oracle/", Oracle.as_view(), name="oracle"),
    

    path("quantify/", Quantify.as_view(), name="quantify"),
    
    # Spectacle
    path("spectacle/", Spectacle.as_view(), name="spectacle"),
    
    # Studio
    path("studio/", Studio.as_view(), name="studio"),
    
    # Syncroth
    path("syncroth/", Syncroth.as_view(), name="syncroth"),
    path(
        "syncroth/weekly-report-pdf/",
        WeeklyReportPDFView.as_view(),
        name="weekly_report_pdf",
    ),
    
    # Vanguard
    path("vanguard/", Vanguard.as_view(), name="vanguard"),
    path(
        "vanguard/api/lookup-packs/",
        LookupPacksApiView.as_view(),
        name="lookup_packs_api",
    ),
    path(
        "vanguard/api/lookup-since/",
        LookupSinceApiView.as_view(),
        name="lookup_since_api",
    ),
]