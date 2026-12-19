"""
URL patterns for the Tickler app.
"""

from django.urls import path
from .views import (
    TicklerView,
    ReminderListView,
    ScheduledTaskListView,
    TicklerAPI,
)

app_name = 'tickler'

urlpatterns = [
    path('', TicklerView.as_view(), name='tickler'),
    path('api/', TicklerAPI.as_view(), name='tickler-api'),
    path('reminders/', ReminderListView.as_view(), name='reminders-list'),
    path('tasks/', ScheduledTaskListView.as_view(), name='tasks-list'),
]