"""
Tickler app URL patterns.

Defines the URL routing for the Tickler web application.
"""

from django.urls import path

from . import views

app_name = "tickler"
urlpatterns = [
    path("", views.index, name="index"),
    path("process/", views.process_zip, name="process_zip"),
]