"""Notes who opened which page, for the launcher's Logs window.

launcher/serve.py decides where the notes are kept. Anywhere else they are dropped.
What people type, such as a name they search for, is never noted.
"""
import logging
import time

from .context_processors import MENU

log = logging.getLogger("gcop.visits")
log.setLevel(logging.INFO)

SKIP = {"still_here", "jsi18n"}  # sent by the page itself, not by a person
NAMES = dict(MENU) | {
    "deceased_members": "Deceased members", "member_attendance": "Attendance of one member", "login_": "Login page", "print_preview": "Member details", "edit_member": "Edit member",
    "card_details": "ID card", "download_pdf": "Member form (PDF)", "check_id": "Scanned card",
    "upload_member_image": "Member photo", "print_attendance": "Attendance (PDF)",
    "registration_checklist": "Registration checklist", "registration_complete": "Registration complete",
}
PROBLEMS = {400: "not accepted", 403: "NOT ALLOWED", 404: "not found", 409: "not saved: clashed with other details",
            429: "too many wrong passwords"}


def person(user):
    if not user.is_authenticated:
        return "Someone not logged in"
    name = " ".join(user.get_full_name().split())
    return f"{name} ({user.username})" if name else user.username


def describe(request, status):
    match = request.resolver_match
    page = match.url_name or match.route
    if request.method == "POST" and page in ("login_", "login"):
        return "logged in" if status == 302 and request.user.is_authenticated else "tried to log in"
    if page == "logout":
        return "logged out"
    words = NAMES.get(page) or page.replace("_", " ").replace("-", " ").capitalize()
    if "admin" in match.namespaces:
        words = f"Admin: {words}"
    number = match.kwargs.get("member_id")
    if number and str(number).isdigit():
        words += f", member {number}"
    if request.GET.get("download") in ("pdf", "xlsx"):
        words += f", {request.GET['download']} file"
    return ("sent " if request.method == "POST" else "opened ") + words


class VisitMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        start, before = time.monotonic(), person(request.user)
        response = self.get_response(request)
        match, status = request.resolver_match, response.status_code
        # The launcher looks at the login page every few seconds to see that the app is running
        launcher = request.headers.get("User-Agent") == "GCOP-Launcher" and not request.user.is_authenticated
        # No match: a picture, a stylesheet or a wrong address
        if match and match.url_name not in SKIP and not launcher:
            who = person(request.user) if request.user.is_authenticated else before
            problem = PROBLEMS.get(status, "FAILED" if status >= 400 else "")
            if status == 403 and request.path == "/" and request.method == "POST":
                problem = "wrong name or password"
            log.info("%s %s%s [%.1f s]", who, describe(request, status), f" - {problem}" if problem else "",
                     time.monotonic() - start)
        return response
