from django.contrib import admin
from .models import *

# Users and groups are managed with Django's own screens, which hide passwords.
# The raw login, session and permission tables are left out on purpose.

admin.site.register(Branches)
admin.site.register(Groups)
admin.site.register(Joinedgroups)
admin.site.register(Member)
admin.site.register(ChurchPositions)
admin.site.register(Relations)


@admin.register(MemberChange)
class MemberChangeAdmin(admin.ModelAdmin):
    """Read-only, so the history can be trusted."""
    list_display = ("changed_at", "member_name", "action", "changed_by")
    search_fields = ("member_name", "changed_by")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
