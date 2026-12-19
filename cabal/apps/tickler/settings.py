"""
Settings for the Tickler app.
"""

from django.conf import settings

# Default settings for tickler app
TICKLER_DEFAULT_REMINDERS = getattr(settings, 'TICKLER_DEFAULT_REMINDERS', [
    {
        'name': 'Weekly Show Reminder',
        'description': 'Reminder for weekly show preparation',
        'frequency': 'weekly',
        'day_of_week': 6,  # Sunday
        'enabled': True,
    },
    {
        'name': 'Monthly Inventory Check',
        'description': 'Monthly inventory review reminder',
        'frequency': 'monthly',
        'day_of_month': 1,
        'enabled': True,
    },
])

TICKLER_DEFAULT_SCHEDULED_TASKS = getattr(settings, 'TICKLER_DEFAULT_SCHEDULED_TASKS', [
    {
        'name': 'Convergence Pipeline Run',
        'description': 'Automated convergence pipeline execution',
        'schedule': 'weekly',
        'day_of_week': 6,  # Sunday
        'enabled': True,
    },
])