from django.contrib.auth.models import AbstractUser
from django.db import models

from apps.core.models import UUIDModel


class User(UUIDModel, AbstractUser):
    company = models.ForeignKey("organizations.Company", null=True, blank=True, on_delete=models.SET_NULL, related_name="users")
    phone = models.CharField(max_length=32, blank=True)
    preferred_language = models.CharField(max_length=8, default="fa")
    preferred_calendar = models.CharField(
        max_length=16, choices=[("jalali", "Jalali"), ("gregorian", "Gregorian")], default="jalali"
    )
    timezone = models.CharField(max_length=64, default="UTC")
    email = models.EmailField(unique=True)

    def __str__(self):
        return self.username
