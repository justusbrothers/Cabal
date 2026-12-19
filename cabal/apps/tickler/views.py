"""
Views for the Tickler app.

This module contains the Django views for managing reminders and scheduled tasks.
"""

from django.http import JsonResponse
from django.views import View
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_exempt
import json

from .models import Reminder, ScheduledTask


class TicklerView(View):
    """Base view for tickler app."""
    
    def get(self, request):
        """Handle GET requests."""
        return JsonResponse({'message': 'Tickler app is running'})
    
    @method_decorator(csrf_exempt)
    def post(self, request):
        """Handle POST requests."""
        try:
            data = json.loads(request.body)
            return JsonResponse({'status': 'success', 'data': data})
        except Exception as e:
            return JsonResponse({'status': 'error', 'message': str(e)}, status=400)


class ReminderListView(View):
    """View for listing reminders."""
    
    def get(self, request):
        """Get all reminders."""
        reminders = Reminder.objects.all()
        reminder_data = [
            {
                'id': r.id,
                'name': r.name,
                'description': r.description,
                'frequency': r.frequency,
                'enabled': r.enabled,
                'created_at': r.created_at.isoformat() if r.created_at else None,
            }
            for r in reminders
        ]
        return JsonResponse({'reminders': reminder_data})


class ScheduledTaskListView(View):
    """View for listing scheduled tasks."""
    
    def get(self, request):
        """Get all scheduled tasks."""
        tasks = ScheduledTask.objects.all()
        task_data = [
            {
                'id': t.id,
                'name': t.name,
                'description': t.description,
                'schedule': t.schedule,
                'enabled': t.enabled,
                'created_at': t.created_at.isoformat() if t.created_at else None,
            }
            for t in tasks
        ]
        return JsonResponse({'tasks': task_data})


class TicklerAPI(View):
    """Main API endpoint for tickler app."""
    
    def get(self, request):
        """Get tickler status."""
        return JsonResponse({
            'status': 'ok',
            'app': 'tickler',
            'version': '0.1.0'
        })