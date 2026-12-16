"""
URL patterns for the Cabal plugin.
"""

from django.urls import path, include

# Import all apps from the apps package
from .apps import (
    Avisia,
    Cerebro,
    Convergence,
    Dewey,
    Fusion,
    Forge,
    Nexus,
    NightwatchHub,
    NightwatchImport,
    NightwatchLunar,
    NightwatchOverlap,
    NightwatchPenguin,
    NightwatchSeries,
    NightwatchWeek,
    Oracle,
    Quantify,
    Spectacle,
    Studio,
    Syncroth,
    Vanguard,
    assemble,
    clear_customers,
    get_customers,
    LookupPacksApiView,
    LookupSinceApiView,
    move_items,
    quantify_skipped,
    upload_customers,
    WeeklyReportPDFView,
)

urlpatterns = [
    # Avisia
    path("avisia/", Avisia, name="avisia"),
    
    # Cerebro
    path("cerebro/", Cerebro.as_view(), name="cerebro"),
    path("cerebro/generate-excel/", generate_excel, name="generate_excel"),
    path("cerebro/get-customers/", get_customers, name="get_customers"),
    path("cerebro/upload-customers/", upload_customers, name="upload_customers"),
    
    # Convergence
    path("convergence/", Convergence.as_view(), name="convergence"),
    path("convergence/assemble/", assemble, name="assemble"),
    path("convergence/quantify-skipped/", quantify_skipped, name="quantify_skipped"),
    
    # Dewey
    path("dewey/", Dewey.as_view(), name="dewey"),
    
    # Fusion (was causing issues before)
    path("fusion/", Fusion, name="fusion"),
    
    # Forge
    path("forge/", Forge, name="forge"),
    
    # Nexus
    path("nexus/", Nexus.as_view(), name="nexus"),
    
    # Nightwatch
    path("nightwatch/", NightwatchHub.as_view(), name="nightwatch"),
    path("nightwatch/import/", NightwatchImport.as_view(), name="nightwatch-import"),
    path("nightwatch/week/", NightwatchWeek.as_view(), name="nightwatch-week"),
    path("nightwatch/lunar/", NightwatchLunar.as_view(), name="nightwatch-lunar"),
    path("nightwatch/penguin/", NightwatchPenguin.as_view(), name="nightwatch-penguin"),
    path("nightwatch/overlap/", NightwatchOverlap.as_view(), name="nightwatch-overlap"),
    path("nightwatch/series/", NightwatchSeries.as_view(), name="nightwatch-series"),
    
    # Oracle
    path("oracle/", Oracle.as_view(), name="oracle"),
    
    # Quantify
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