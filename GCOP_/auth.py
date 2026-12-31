"""Login that stops password guessing, for both the app and the Admin area.

After MAX_ATTEMPTS wrong passwords for one username, that username has to wait.
Attempts are counted in the database so the limit holds across server processes.
"""
from datetime import timedelta

from django.contrib.auth.backends import ModelBackend
from django.core.exceptions import PermissionDenied
from django.utils import timezone

from .models import LoginAttempt

MAX_ATTEMPTS = 10
WAIT_MINUTES = 15


def _key(username):
    return str(username).strip().lower()[:150]


def is_locked(username):
    since = timezone.now() - timedelta(minutes=WAIT_MINUTES)
    recent = LoginAttempt.objects.filter(username=_key(username), attempted_at__gte=since)
    return recent.count() >= MAX_ATTEMPTS


class LimitedModelBackend(ModelBackend):
    def authenticate(self, request, username=None, password=None, **kwargs):
        if username is None or password is None:
            return None
        if is_locked(username):
            # Not counted, so the wait ends even if someone keeps trying
            raise PermissionDenied("Too many login attempts")
        # Counted before checking, so many guesses at once can't slip through
        attempt = LoginAttempt.objects.create(username=_key(username))
        user = super().authenticate(request, username=username, password=password, **kwargs)
        old = timezone.now() - timedelta(minutes=WAIT_MINUTES)
        LoginAttempt.objects.filter(attempted_at__lt=old).delete()
        if user is not None:
            LoginAttempt.objects.filter(username=attempt.username).delete()
        return user
