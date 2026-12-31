"""Menu shown at the top of every page, limited to pages the user can open."""
from .access import pages_for

MENU = [
    ("dashboard", "Dashboard"),
    ("user_form", "Register member"),
    ("member_form_view", "Find member"),
    ("member_list", "Member list"),
    ("members_without_images", "Missing photos"),
    ("to_print", "To print"),
    ("qr_code", "Scan QR"),
    ("attendance", "Attendance"),
    ("attendance_list", "Attendance list"),
]


def navigation(request):
    user = getattr(request, "user", None)
    if user is None or not user.is_authenticated:
        return {}
    pages = pages_for(user)
    current = request.resolver_match.url_name if request.resolver_match else None
    return {
        "can_open": pages,
        "menu": [
            {"url": name, "label": label, "current": name == current}
            for name, label in MENU
            if name in pages
        ],
    }
