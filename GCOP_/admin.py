from django import forms
from django.contrib import admin
from django.contrib.auth.admin import GroupAdmin, UserAdmin
from django.contrib.auth.forms import UserChangeForm
from django.contrib.auth.models import Group, User

from .access import ALL_BRANCHES, TASKS, TICK, save_ticks, ticks_for
from .forms import DeathCheck, MemberImageUploadForm
from .models import *

# Users and groups are managed with Django's own screens, which hide passwords.
# The raw login, session and permission tables are left out on purpose.


# Names shown in the admin area. Set here, not in the models, so no database update is needed.
for model, one, many in (
    (Branches, "church branch", "church branches"), (Groups, "church group", "church groups"),
    (Joinedgroups, "group member", "group members"), (ChurchPositions, "position", "positions"),
    (Relations, "relative", "relatives"), (MemberChange, "change", "history of changes"),
):
    model._meta.verbose_name, model._meta.verbose_name_plural = one, many


def column(field, heading):
    """A list column with a clear heading. The database calls the surname f_name."""
    @admin.display(description=heading, ordering=field)
    def value(row):
        for name in field.split("__"):
            row = getattr(row, name, None)
        return row
    value.__name__ = field
    return value


SURNAME, OTHER_NAMES = column("f_name", "Surname"), column("l_name", "Other names")
LABELS = {"f_name": "Surname", "l_name": "Other names", "nxt_of_kin": "Next of kin",
          "emergency_num": "Emergency contact number", "welfare_card_num": "Welfare card number",
          "tithe_card_num": "Tithe and dues card number", "church_id": "Card number",
          "baptism_status": "Baptized", "baptist_at_gcop": "Baptized at GCOP", "is_printed": "Form downloaded"}


def named(box, field):
    if box and field.name in LABELS:
        box.label = LABELS[field.name]
    return box


MEMBER = (column("member__f_name", "Surname"), column("member__l_name", "Other names"))


@admin.register(Branches)
class BranchesAdmin(admin.ModelAdmin):
    list_display = search_fields = ("branch_name", "branch_location")


@admin.register(Groups)
class GroupsAdmin(admin.ModelAdmin):
    search_fields = ("group_name",)


@admin.register(Joinedgroups)
class JoinedgroupsAdmin(admin.ModelAdmin):
    list_display = ("id", *MEMBER, column("group__group_name", "Church group"))
    list_select_related = ("member", "group")
    search_fields = ("member__f_name", "member__l_name", "group__group_name")


@admin.register(ChurchPositions)
class ChurchPositionsAdmin(admin.ModelAdmin):
    list_display = ("position_name", *MEMBER)
    list_select_related = ("member",)
    search_fields = ("position_name", "member__f_name", "member__l_name")


class RelationsAdminForm(DeathCheck, forms.ModelForm):
    pass


@admin.register(Relations)
class RelationsAdmin(admin.ModelAdmin):
    form = RelationsAdminForm
    list_display = (SURNAME, OTHER_NAMES, "relationship", "phone_number", "is_deceased")
    list_filter = ("is_deceased",)
    search_fields = ("f_name", "l_name", "relationship", "phone_number")

    def formfield_for_dbfield(self, field, request, **kwargs):
        return named(super().formfield_for_dbfield(field, request, **kwargs), field)


ADMIN_ONLY = ("These only work inside this Admin area, and only for people with Staff status. "
              "They do not open any page of the app.")


class NoTicks:
    """Leaves the page ticks out of Django's permission boxes: they have their own."""
    def formfield_for_manytomany(self, db_field, request=None, **kwargs):
        box = super().formfield_for_manytomany(db_field, request, **kwargs)
        if box and db_field.name in ("permissions", "user_permissions"):
            box.queryset = box.queryset.exclude(codename__startswith=TICK)
            box.help_text = f"{ADMIN_ONLY} {box.help_text}"
        return box


class UserForm(UserChangeForm):
    app_pages = forms.MultipleChoiceField(
        label="Pages", required=False, widget=forms.CheckboxSelectMultiple,
        choices=[(code, label) for code, (label, _) in TASKS.items()],
        help_text="The dashboard is always open.")
    app_branches = forms.MultipleChoiceField(
        label="Branches", required=False, widget=forms.CheckboxSelectMultiple,
        help_text="The ticked pages only show members of these branches. "
                  "Scan QR accepts the card of any branch.")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["app_branches"].choices = [
            (ALL_BRANCHES, "All branches"),
            *((str(b.pk), b.branch_name) for b in Branches.objects.order_by("branch_name"))]
        if self.instance.pk:
            tasks, branches = ticks_for(self.instance)
            self.initial |= {"app_pages": sorted(tasks), "app_branches": sorted(branches)}
        if "user_permissions" in self.initial:  # so the history doesn't mention ticks as permissions
            self.initial["user_permissions"] = [
                p for p in self.initial["user_permissions"] if not p.codename.startswith(TICK)]

    def clean(self):
        data = super().clean()
        if not {"app_pages", "app_branches"} & set(self.errors):
            if data.get("app_pages") and not data.get("app_branches"):
                self.add_error("app_branches", "Tick at least one branch, or All branches.")
            if data.get("app_branches") and not data.get("app_pages"):
                self.add_error("app_pages", "Tick at least one page, or untick the branches.")
        return data


admin.site.unregister([User, Group])


@admin.register(User)
class PersonAdmin(NoTicks, UserAdmin):
    form = UserForm
    fieldsets = (
        UserAdmin.fieldsets[0], UserAdmin.fieldsets[1],
        ("Account type and groups", {"fields": ("is_active", "is_staff", "is_superuser", "groups")}),
        ("Pages this person can open", {
            "fields": ("app_pages", "app_branches"), "classes": ("page-ticks",),
            "description": "Tick what this person can open, then save. This is added to what their groups "
                           "already give them. Superusers can open everything, so they need no ticks."}),
        ("Admin area permissions", {"fields": ("user_permissions",), "classes": ("collapse",)}),
        UserAdmin.fieldsets[3],
    )

    def save_related(self, request, form, formsets, change):
        super().save_related(request, form, formsets, change)
        if "app_pages" in form.cleaned_data:  # not on the short "Add user" page
            save_ticks(form.instance, set(form.cleaned_data["app_pages"]), set(form.cleaned_data["app_branches"]))


@admin.register(Group)
class AccessGroupAdmin(NoTicks, GroupAdmin):
    pass


class MemberAdminForm(DeathCheck, MemberImageUploadForm):
    """All the member's details, with the same photo check as the app."""
    class Meta(MemberImageUploadForm.Meta):
        fields = "__all__"


@admin.register(Member)
class MemberAdmin(admin.ModelAdmin):
    form = MemberAdminForm
    list_display = ("member_id", SURNAME, OTHER_NAMES, "phone_number", column("church_id", "Card number"),
                    "is_deceased")
    list_filter = ("is_deceased",)
    list_display_links = ("member_id", SURNAME)
    search_fields = ("f_name", "l_name", "phone_number", "church_id", "=member_id")

    def formfield_for_dbfield(self, field, request, **kwargs):
        return named(super().formfield_for_dbfield(field, request, **kwargs), field)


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
