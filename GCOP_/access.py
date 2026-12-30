"""Which pages each group of users can open.

Superusers can open everything. Someone in several groups gets all of their
pages. Someone in no group only gets the dashboard. A page that is not listed
here can only be opened by superusers.
"""
from django.shortcuts import render

EVERYONE = {"login_", "dashboard", "still_here"}

REGISTER = {"user_form", "registration_complete"}
PHOTOS = {"members_without_images", "upload_member_image"}
MEMBERS = {
    "member_form_view",
    "users_search_view",
    "print_preview",
    "edit_member",
    "download_pdf",
    "card_details",
    "member_list",
}
ATTENDANCE = {
    "qr_code",
    "check_id",
    "attendance",
    "attendance-mercy-temple",
    "print_attendance",
}
PRINTING = {"to_print"}
ALL_PAGES = EVERYONE | REGISTER | PHOTOS | MEMBERS | ATTENDANCE | PRINTING

# Names must match the groups in the Admin area exactly
GROUP_PAGES = {
    "2 REGISTRANTS(ADD MEMBERS ONLY)": REGISTER,
    "2 ADDING IMAGES GROUP": PHOTOS,
    "3 DETIALS EDIT": MEMBERS,
}


def pages_for(user):
    if user.is_superuser:
        return ALL_PAGES
    if hasattr(user, "_gcop_pages"):
        return user._gcop_pages  # already looked up for this page load
    pages = set(EVERYONE)
    for name in user.groups.values_list("name", flat=True):
        if name.startswith("QR ADMINS"):  # one group per branch
            pages |= ATTENDANCE
        pages |= GROUP_PAGES.get(name, set())
    user._gcop_pages = pages
    return pages


class GroupAccessMiddleware:
    """Blocks app pages the user's groups don't include."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        return self.get_response(request)

    def process_view(self, request, view_func, view_args, view_kwargs):
        if view_func.__module__ != "GCOP_.views" or not request.user.is_authenticated:
            return None  # Admin has its own checks; login is handled earlier
        if request.user.is_superuser:
            return None
        if request.resolver_match.url_name in pages_for(request.user):
            return None
        return render(request, "403.html", status=403)
