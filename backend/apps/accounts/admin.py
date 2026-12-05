from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin

from .models import User


@admin.register(User)
class UserAdmin(BaseUserAdmin):
    """System administrators create users here (Admin → Users); project access is then given in Projects → project → Members."""
    list_display = ("username", "first_name", "last_name", "email", "company", "is_active", "is_superuser")
    list_filter = ("is_active", "is_superuser", "company")
    search_fields = ("username", "first_name", "last_name", "email")
    fieldsets = (*BaseUserAdmin.fieldsets, ("Organization", {"fields": ("company",)}))
    add_fieldsets = ((None, {"classes": ("wide",), "fields": ("username", "first_name", "last_name", "email", "company", "password1", "password2")}),)
