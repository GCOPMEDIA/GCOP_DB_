"""Keeps four groups for every church branch, such as "Mercy Temple: Registrants".

What each one can open is in access.py. The groups are made when a branch is
added (and by "manage.py migrate"), and renamed when the branch is renamed.
"""
from django.contrib.auth.models import Group
from django.db import connections
from django.db.models.signals import post_migrate, post_save, pre_save
from django.dispatch import receiver

from .access import BRANCH_ROLES, group_name
from .models import Branches


def make_groups(branches, using="default"):
    for branch in branches:
        for role in BRANCH_ROLES:
            Group.objects.using(using).get_or_create(name=group_name(branch.branch_name, role))


@receiver(post_migrate)
def after_migrate(sender, using, **kwargs):
    if sender.name == "GCOP_" and Branches._meta.db_table in connections[using].introspection.table_names():
        make_groups(Branches.objects.using(using), using)


@receiver(pre_save, sender=Branches)
def branch_renamed(instance, using, **kwargs):
    old = Branches.objects.using(using).filter(pk=instance.pk).first()
    if old is None:
        return
    groups = Group.objects.using(using)
    for role in BRANCH_ROLES:
        before, after = group_name(old.branch_name, role), group_name(instance.branch_name, role)
        if before != after and not groups.filter(name=after).exists():
            groups.filter(name=before).update(name=after)


@receiver(post_save, sender=Branches)
def branch_saved(instance, using, **kwargs):
    make_groups([instance], using)
