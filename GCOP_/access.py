"""Which pages each person can open: from their groups, and from the boxes
ticked for them in the Admin area (see TASKS below).

Superusers can open everything. Someone in several groups gets all of their
pages. Someone with no group and no ticks only gets the dashboard. A page that is not listed
here can only be opened by superusers.

Every church branch also has its own groups, such as "Mercy Temple: Admin".
People in those only see and change members of that branch. The older groups
below cover all branches, so someone in both kinds sees all branches.
"""
from django.contrib.auth.models import Permission
from django.contrib.contenttypes.models import ContentType
from django.shortcuts import render

from .models import Branches

EVERYONE = {"login_", "dashboard", "still_here"}

REGISTER = {"user_form", "registration_complete", "registration_checklist"}
PHOTOS = {"members_without_images", "upload_member_image"}
MEMBERS = {
    "member_form_view",
    "users_search_view",
    "print_preview",
    "edit_member",
    "download_pdf",
    "card_details",
    "member_list",
    "deceased_members",
    "attendance_list",
    "member_attendance",
}
ATTENDANCE = {
    "qr_code",
    "check_id",
    "attendance",
    "attendance-mercy-temple",
    "print_attendance",
}
PRINTING = {"to_print"}
ATTENDANCE_LIST = {"attendance_list", "member_attendance"}  # the list, and one person's attendance
ALL_PAGES = EVERYONE | REGISTER | PHOTOS | MEMBERS | ATTENDANCE | PRINTING

# Not pages: what else a group may do
FILES = {"attendance_list_files"}  # download the attendance list, not only look at it

# Names must match the groups in the Admin area exactly
GROUP_PAGES = {
    "2 REGISTRANTS(ADD MEMBERS ONLY)": REGISTER,
    "2 ADDING IMAGES GROUP": PHOTOS,
    "3 DETIALS EDIT": MEMBERS | FILES,
}

# Groups for each branch are called "<branch name>: <role>". See branch_groups.py
BRANCH_ROLES = {
    "Admin": REGISTER | PHOTOS | MEMBERS | PRINTING | FILES | (ATTENDANCE - {"attendance-mercy-temple"}),
    "Registrants": REGISTER,
    "Details edit": MEMBERS | FILES,
    "Attendance list only": ATTENDANCE_LIST,
}

FIND = {"member_form_view", "users_search_view", "print_preview"}

# The boxes on a person's page in the Admin area: {code: (label, pages)}. The code
# is saved in the database, so don't change it. Each box includes every page it needs.
TASKS = {
    "register": ("Register member", REGISTER),
    "find": ("Find member: view a member's details", FIND),
    "edit": ("Edit member details (includes Find member)", FIND | {"edit_member"}),
    "member_list": ("Member list and deceased members: view and download", {"member_list", "deceased_members"}),
    "photos": ("Missing photos: add or change photos", PHOTOS),
    "printing": ("To print: download member forms and ID cards", PRINTING | {"download_pdf", "card_details"}),
    "scan": ("Scan QR: record attendance", {"qr_code", "check_id"}),
    "attendance": ("Attendance: view and download today's attendance", {"attendance", "print_attendance"}),
    "attendance_list": ("Attendance list: view only", ATTENDANCE_LIST),
    "attendance_files": ("Attendance list: view and download", ATTENDANCE_LIST | FILES),
}

# Ticks are kept as Django permissions given to the person, with these codes:
# "gcop:page:<task>", "gcop:branch:<branch number>" and "gcop:branch:all"
TICK = "gcop:"
ALL_BRANCHES = "all"


def ticks_for(user):
    """(tasks, branches) ticked for this person, as sets of text."""
    ticks = {"page": set(), "branch": set()}
    for code in user.user_permissions.filter(codename__startswith=TICK).values_list("codename", flat=True):
        _, kind, value = code.split(":", 2)
        ticks.setdefault(kind, set()).add(value)
    return ticks["page"], ticks["branch"]


def save_ticks(user, tasks, branches):
    """Replaces this person's ticks. Their other permissions are left alone."""
    names = {f"{TICK}page:{t}": f"Open page: {TASKS[t][0]}" for t in tasks}
    if tasks:
        branches = {ALL_BRANCHES} if ALL_BRANCHES in branches else branches
        names |= {f"{TICK}branch:{b}": f"Pages for branch: {b}" for b in branches}
    kind = ContentType.objects.get_for_model(Branches)
    chosen = [Permission.objects.get_or_create(content_type=kind, codename=code, defaults={"name": name})[0]
              for code, name in names.items()]
    user.user_permissions.remove(*user.user_permissions.filter(codename__startswith=TICK))
    user.user_permissions.add(*chosen)
    user.__dict__.pop("_gcop_reach", None)


def tidy(name):
    return " ".join(str(name or "").split())


def group_name(branch_name, role):
    return f"{tidy(branch_name)}: {role}"


def reach(user):
    """{page: branches}. None means every branch; otherwise a set of branch numbers."""
    if hasattr(user, "_gcop_reach"):
        return user._gcop_reach  # already looked up for this page load
    if user.is_superuser:
        found = dict.fromkeys(ALL_PAGES | FILES)
    else:
        found, own = {}, []
        for name in user.groups.values_list("name", flat=True):
            branch, _, role = name.rpartition(": ")
            if branch and role in BRANCH_ROLES:
                own.append((branch.lower(), role))
            elif name.startswith("QR ADMINS"):
                found.update(dict.fromkeys(ATTENDANCE))
            else:
                found.update(dict.fromkeys(GROUP_PAGES.get(name, ())))
        tasks, ticked = ticks_for(user)
        ticked_pages = set().union(*(TASKS[t][1] for t in tasks if t in TASKS))
        if ALL_BRANCHES in ticked:
            found.update(dict.fromkeys(ticked_pages))
            ticked_pages = set()
        everywhere = bool(found) or not (own or ticked_pages)
        branches = {}
        if own:
            for pk, name in Branches.objects.values_list("pk", "branch_name"):
                branches.setdefault(tidy(name).lower(), set()).add(pk)
        for branch, role in own:
            for page in BRANCH_ROLES[role] if branch in branches else ():
                if page not in found:
                    found[page] = set()
                if found[page] is not None:
                    found[page] |= branches[branch]
        for page in ticked_pages:  # no branch ticked means nobody is shown, never everybody
            if found.setdefault(page, set()) is not None:
                found[page] |= {int(b) for b in ticked}
        totals = None if everywhere else set().union(*(b for b in found.values() if b))
        found.update(dict.fromkeys(EVERYONE, totals))
    user._gcop_reach = found
    return found


def branches_for(user, page):
    """The branches whose members this person may see on a page. None means all."""
    return reach(user).get(page, set())


def pages_for(user):
    return reach(user).keys()


class GroupAccessMiddleware:
    """Blocks app pages the user's groups and ticks don't include."""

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
