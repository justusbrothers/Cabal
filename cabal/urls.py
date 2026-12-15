# /plugins/Cabal/cabal/urls.py

from django.urls import path
from django.views.generic import TemplateView

from .apps import (
    AttachPartImage,
    Avisia,
    Cerebro,
    Convergence,
    Dewey,
    Forge,
    LookupPacksApiView,
    LookupSinceApiView,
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
    WeeklyReportPDFView,
    assemble,  # Convergence
    quantify_skipped,  # Convergence zero-stock -> Quantify handoff
    clear_customers,
    generate_excel,  # Cerebro
    get_customers,
    upload_customers,
)

# Webhook app for live show notifications
from .apps.webhook import views as webhook_views



app_name = "cabal"

urlpatterns = [
    path("", TemplateView.as_view(template_name="cabal/cabal.html"), name="portal"),
    path("api/avisia/customers/", get_customers, name="avisia-get-customers"),
    path(
        "api/avisia/customers/upload/", upload_customers, name="avisia-upload-customers"
    ),
    path("api/avisia/customers/clear/", clear_customers, name="avisia-clear-customers"),
    path("attach-image/", AttachPartImage.as_view(), name="attach-image"),
    path("avisia/", Avisia.as_view(), name="avisia"),
    path("cerebro/", Cerebro, name="cerebro"),
    path("cerebro/generate-excel/", generate_excel, name="generate_excel"),
    path("convergence/", Convergence.as_view(), name="convergence"),
    path("convergence/assemble/", assemble, name="convergence-assemble"),
    path(
        "convergence/quantify-skipped/",
        quantify_skipped,
        name="convergence-quantify-skipped",
    ),
    path("dewey/", Dewey.as_view(), name="dewey"),
    path("forge/", Forge, name="forge"),
    path("nexus/", Nexus.as_view(), name="nexus"),
    path("oracle/", Oracle.as_view(), name="oracle"),
    path("quantify/", Quantify.as_view(), name="quantify"),
    path("spectacle/", Spectacle.as_view(), name="spectacle"),
    path("studio/", Studio.as_view(), name="studio"),
    path("syncroth/", Syncroth.as_view(), name="syncroth"),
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
    path(
        "syncroth/weekly-report-pdf/",
        WeeklyReportPDFView.as_view(),
        name="weekly_report_pdf",
    ),
    # Nightwatch
    path("nightwatch/", NightwatchHub.as_view(), name="nightwatch"),
    path("nightwatch/import/", NightwatchImport.as_view(), name="nightwatch-import"),
    path("nightwatch/week/", NightwatchWeek.as_view(), name="nightwatch-week"),
    path("nightwatch/lunar/", NightwatchLunar.as_view(), name="nightwatch-lunar"),
    path("nightwatch/penguin/", NightwatchPenguin.as_view(), name="nightwatch-penguin"),
    path("nightwatch/overlap/", NightwatchOverlap.as_view(), name="nightwatch-overlap"),
    path("nightwatch/series/", NightwatchSeries.as_view(), name="nightwatch-series"),
    # Webhook for show live notifications
    path("webhook/show-live/", webhook_views.webhook_show_live, name="show_live_webhook"),
]
