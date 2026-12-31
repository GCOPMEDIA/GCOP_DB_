"""Who is using the app right now. Shown to superusers on the dashboard.

Open pages check in every minute (see base.html), so someone filling in a long
form still counts. Kept in memory: it starts empty when the app restarts, and
only works while the app runs as one process, as launcher/serve.py does.
"""
import time
from threading import Lock

from django.contrib.auth.signals import user_logged_out
from django.dispatch import receiver

ONLINE_SECONDS = 150  # two missed check-ins

_seen = {}  # user id -> (name, when)
_lock = Lock()


def people_online():
    """Names, in alphabetical order. Someone on two devices counts once."""
    since = time.monotonic() - ONLINE_SECONDS
    with _lock:
        for user_id in [i for i, (_, when) in _seen.items() if when < since]:
            del _seen[user_id]
        return sorted((name for name, _ in _seen.values()), key=str.lower)


@receiver(user_logged_out)
def forget(user, **kwargs):
    if user is not None:
        with _lock:
            _seen.pop(user.pk, None)


class OnlineMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        return self.get_response(request)

    def process_view(self, request, *args):
        user = request.user
        if user.is_authenticated:
            with _lock:
                _seen[user.pk] = (user.get_full_name() or user.username, time.monotonic())
