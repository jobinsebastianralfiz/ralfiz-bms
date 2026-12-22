"""A holiday message HR writes for interns and staff: a festive page with a private link."""
import secrets
import uuid

from django.contrib.auth.models import User
from django.db import models


def new_token():
    return secrets.token_urlsafe(9)


class HolidayMessage(models.Model):
    THEMES = [('star', 'Christmas'), ('flower', 'Onam and Vishu flowers'), ('lamp', 'Lamps'),
              ('moon', 'Moon and lanterns'), ('wheel', 'Indian flag'), ('leaf', 'Kerala backwaters')]
    AUDIENCES = [('all', 'Interns and staff'), ('interns', 'Interns only'), ('staff', 'Staff only')]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    token = models.CharField(max_length=24, unique=True, default=new_token, editable=False)
    name = models.CharField('Holiday', max_length=120)
    start = models.DateField('Closed from')
    end = models.DateField('Closed until')
    title = models.CharField('Greeting', max_length=80)
    message = models.TextField(max_length=1000)
    theme = models.CharField('Picture', max_length=10, choices=THEMES, default='leaf')
    audience = models.CharField('For', max_length=10, choices=AUDIENCES, default='all')
    sent_at = models.DateTimeField(null=True, blank=True)
    sent_count = models.PositiveIntegerField(default=0)
    created_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-start', '-created_at']

    @property
    def days(self):
        return (self.end - self.start).days + 1

    def __str__(self):
        return f'{self.title} ({self.start})'
