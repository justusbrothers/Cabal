"""
Models for the Tickler app.

This module defines the database models for reminders and scheduled tasks.
"""

from django.db import models
from django.utils import timezone


class Reminder(models.Model):
    """Model for storing reminder information."""
    
    FREQUENCY_CHOICES = [
        ('daily', 'Daily'),
        ('weekly', 'Weekly'),
        ('monthly', 'Monthly'),
        ('yearly', 'Yearly'),
    ]
    
    name = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    frequency = models.CharField(max_length=20, choices=FREQUENCY_CHOICES)
    enabled = models.BooleanField(default=True)
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)
    
    # Frequency-specific fields
    day_of_week = models.IntegerField(null=True, blank=True, help_text="Day of week (0=Monday, 6=Sunday)")
    day_of_month = models.IntegerField(null=True, blank=True, help_text="Day of month")
    
    class Meta:
        """Meta options for Reminder model."""
        ordering = ['name']
        
    def __str__(self):
        return self.name


class ScheduledTask(models.Model):
    """Model for storing scheduled tasks."""
    
    SCHEDULE_CHOICES = [
        ('daily', 'Daily'),
        ('weekly', 'Weekly'),
        ('monthly', 'Monthly'),
        ('yearly', 'Yearly'),
    ]
    
    name = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    schedule = models.CharField(max_length=20, choices=SCHEDULE_CHOICES)
    enabled = models.BooleanField(default=True)
    created_at = models.DateTimeField(default=timezone.now)
    updated_at = models.DateTimeField(auto_now=True)
    
    # Schedule-specific fields
    day_of_week = models.IntegerField(null=True, blank=True, help_text="Day of week (0=Monday, 6=Sunday)")
    day_of_month = models.IntegerField(null=True, blank=True, help_text="Day of month")
    
    class Meta:
        """Meta options for ScheduledTask model."""
        ordering = ['name']
        
    def __str__(self):
        return self.name