"""Edit history, and protection against two people overwriting each other."""
from django import forms
from django.core import signing
from django.db import models

from .models import MemberChange

SALT = "edit-member"


def plain(value):
    """A comparable, storable form of a field value."""
    if value is None:
        return ""
    if isinstance(value, models.Model):
        return str(value.pk)
    if isinstance(value, (list, tuple, set)):
        return ",".join(sorted(str(v) for v in value))
    if hasattr(value, "isoformat"):
        return value.isoformat()
    return str(value).replace("\r\n", "\n").strip()


def snapshot(*forms):
    """The saved values behind some unsubmitted model forms."""
    return {n: plain(f.get_initial_for_field(f.fields[n], n)) for f in forms for n in f.fields}


def seal(values):
    return signing.dumps(values, salt=SALT, compress=True)


def unseal(token):
    try:
        return signing.loads(token or "", salt=SALT)
    except signing.BadSignature:
        return None


def readable(field, value):
    """A value as people see it: 'Mercy Temple' rather than '1'."""
    if value == "":
        return "blank"
    choices = getattr(field, "choices", None) or getattr(field.widget, "choices", None) or []
    labels = {str(k): str(v) for k, v in choices}
    if isinstance(field, forms.MultipleChoiceField):
        return ", ".join(sorted(labels.get(v, v) for v in value.split(",")))
    return labels.get(value) or {"True": "Yes", "False": "No"}.get(value, value)


def record_change(request, member, action, changes=()):
    MemberChange.objects.create(
        member_id=member.pk,
        member_name=f"{member.f_name} {member.l_name}"[:201],
        changed_by=request.user.username,
        action=action,
        changes=[list(c) for c in changes],
    )
