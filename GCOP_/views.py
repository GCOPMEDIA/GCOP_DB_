from django.shortcuts import render, redirect
from django.contrib.auth.models import User
from django.contrib.sessions.models import Session
from django.db import IntegrityError, transaction
from django.http import HttpResponse
from django.contrib.auth import authenticate, login
from datetime import date
import hashlib
import json
import os
import re
import qrcode
import base64
from io import BytesIO
from django.shortcuts import render
from datetime import date
from .forms import (
    UserDetailsForm,
    FurtherQuestionsForm,
    NextForm,
    FatherForm,
    MotherForm,
    SurvivorForm,
    SpouseForm,
    EditMemberForm,
    EditGroupsForm,
    ChildForm,
)
from django.shortcuts import get_object_or_404
from .utils import *
from django.contrib.auth.decorators import login_not_required, login_required
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme, urlencode
import requests
from django.contrib import messages
from .access import branches_for, pages_for
from .auth import WAIT_MINUTES, is_locked
from .charts import charts_for
from .checklist import checklist_pdf
from .history import plain, readable, record_change, seal, snapshot, unseal
from .models import Joinedgroups, MemberChange, Relations
from .online import people_online
from . import attendance_list as absences
from . import member_list as lists
from .pdf import ChurchPDF


from django.contrib.auth import authenticate, login
from django.shortcuts import redirect, render
from django.http import HttpResponse
from django.views.csrf import csrf_failure as default_csrf_failure
from django.views.decorators.cache import never_cache


def own_branch(request, rows, field="church_branch", page=None):
    """Only the rows of the branches this person looks after. Everyone else gets all."""
    branches = branches_for(request.user, page or request.resolver_match.url_name)
    return rows if branches is None else rows.filter(**{f"{field}__in": branches})


def csrf_failure(request, reason=""):
    """An out-of-date login page (Safari keeps old copies) gets a fresh one, not an error."""
    if request.path != reverse("login_"):
        return default_csrf_failure(request, reason=reason)
    query = {"expired": 1}
    if request.POST.get("next"):
        query["next"] = request.POST["next"]  # login_ checks it is safe
    return redirect(f"{reverse('login_')}?{urlencode(query)}")


@never_cache  # an old copy's hidden token no longer matches the cookie
@login_not_required
def login_(request):
    if request.method == "GET" and request.user.is_authenticated:
        return redirect("dashboard")

    # Try to get the 'next' parameter from either GET or POST
    next_url = request.GET.get("next") or request.POST.get("next") or ""
    # Only follow links back to this site, never to an outside address
    if not url_has_allowed_host_and_scheme(
        next_url, allowed_hosts={request.get_host()}, require_https=request.is_secure()
    ):
        next_url = ""

    context = {"next": next_url, "expired": request.method == "GET" and "expired" in request.GET}
    if request.method == "POST":
        username = request.POST.get("username", "")
        user = authenticate(
            request, username=username, password=request.POST.get("password")
        )
        if user is not None:
            login(request, user)
            return redirect(next_url or "dashboard")
        context.update(login_failed=True, username=username)
        if is_locked(username):
            context["wait_minutes"] = WAIT_MINUTES

    status = 200
    if context.get("login_failed"):
        status = 429 if "wait_minutes" in context else 403
    return render(request, "registration/login.html", context, status=status)

@login_required(login_url="/", redirect_field_name="next")
def dashboard(request):
    today = timezone.localdate()
    members = own_branch(request, Member.objects.all())
    present = own_branch(request, Attendance.objects.all(), "member__church_branch")
    return render(
        request,
        "dashboard.html",
        {
            "members_count": members.count(),
            "present_count": present.filter(scanned_at__date=today).count(),
            "new_count": members.filter(
                created_at__date__gte=today.replace(day=1)
            ).count(),
            "recent_activities": own_branch(
                request, members, page="member_form_view"
            ).order_by("-member_id")[:10],
            "charts": charts_for(request.user),
            "online": people_online() if request.user.is_superuser else None,
        },
    )


@login_required(login_url="/", redirect_field_name="next")
def still_here(request):
    """Open pages call this every minute; online.py notes who it was."""
    return HttpResponse(status=204)


# --- Member registration -------------------------------------------------
# All steps are on one page (static/js/register.js). The server is contacted
# once, when "Save member" is pressed, and saves everything in one transaction.

REGISTRATION_STAGES = ["Personal details", "Church and family", "Relatives", "Review"]


@login_required(login_url="/", redirect_field_name="next")
def user_form_view(request):
    if request.method == "POST":
        return save_registration(request)
    return render(
        request,
        "form_template.html",
        {
            "stages": REGISTRATION_STAGES,
            "details": UserDetailsForm(),
            "further": FurtherQuestionsForm(branches=branches_for(request.user, "user_form")),
            "spouse": SpouseForm(),
            "father": FatherForm(),
            "mother": MotherForm(),
            "child": NextForm(prefix="child-__n__"),
            "relative": SurvivorForm(prefix="relative-__n__"),
        },
    )


@login_required(login_url="/", redirect_field_name="next")
def registration_checklist(request):
    """What people need to have ready, to print or send to them."""
    reply = HttpResponse(checklist_pdf(), content_type="application/pdf")
    reply["Content-Disposition"] = 'attachment; filename="GCOP-registration-checklist.pdf"'
    return reply


def save_registration(request):
    """Check every answer, then save. Replies with JSON for register.js."""
    data = request.POST
    details = UserDetailsForm(data)
    further = FurtherQuestionsForm(data, branches=branches_for(request.user, "user_form"))
    forms = [details, further]
    relatives = []  # (relationship, form, start of its field names)
    if further.is_valid():
        answers = further.cleaned_data
        if answers["marital_status"] == "married":
            relatives.append(("Spouse", SpouseForm(data), "spouse"))
        if answers["parent_status"] in ("Both", "Only Father"):
            relatives.append(("Father", FatherForm(data), "father"))
        if answers["parent_status"] in ("Both", "Only Mother"):
            relatives.append(("Mother", MotherForm(data), "mother"))
        for i in range(answers["number_of_children"]):
            relatives.append(("Child", NextForm(data, prefix=f"child-{i + 1}"), "child"))
        for i in range(answers["number_of_survivors"]):
            relatives.append(
                (
                    "Close Relative",
                    SurvivorForm(data, prefix=f"relative-{i + 1}"),
                    "survivor",
                )
            )
        forms += [form for _, form, _ in relatives]

    errors = {
        form.add_prefix(name): messages_
        for form in forms
        for name, messages_ in form.errors.items()
    }
    if errors:
        message = "Not saved: some answers need fixing. They are marked below."
        return JsonResponse({"message": message, "errors": errors}, status=400)

    # The same answers from the same form are only ever saved once, even if the
    # request arrives several times (double click, or retry on a bad connection)
    content = [(k, data.getlist(k)) for k in sorted(data) if k != "csrfmiddlewaretoken"]
    key = hashlib.sha256(json.dumps(content).encode()).hexdigest()[:32]
    try:
        with transaction.atomic():
            row = Session.objects.select_for_update().get(
                session_key=request.session.session_key
            )
            session = row.get_decoded()
            done = session.get("registered", {})
            if key not in done:
                member = member_entry(
                    details.cleaned_data,
                    further.cleaned_data,
                    [(kind, form.cleaned_data, start) for kind, form, start in relatives],
                    request.user.first_name or request.user.username,
                )
                record_change(request, member, "Registered")
                done[key] = member.pk
                session["registered"] = dict(list(done.items())[-20:])
                row.session_data = Session.objects.encode(session)
                row.save(update_fields=["session_data"])
    except IntegrityError:
        phone = details.cleaned_data["phone"]
        if phone and Member.objects.filter(phone_number=phone).exists():
            text = "Another member already uses this phone number."
            return JsonResponse(
                {"message": f"Not saved: {text}", "errors": {"phone": [text]}}, status=409
            )
        message = "Not saved: these details clash with an existing member."
        return JsonResponse({"message": message}, status=409)
    return JsonResponse({"url": reverse("registration_complete", args=[done[key]])})


@login_required(login_url="/", redirect_field_name="next")
def registration_complete(request, member_id):
    # Only the person who just registered this member, so registrants can't
    # look through other members by changing the number in the address
    if member_id not in request.session.get("registered", {}).values():
        return redirect("dashboard")
    member = get_object_or_404(Member, member_id=member_id)
    return render(request, "registration_complete.html", {"member": member})


def member_form(request, *args, **kwargs):
    return EditMemberForm(*args, branches=branches_for(request.user, "edit_member"), **kwargs)


def edit_page(request, member, token=None, status=200, **forms):
    form = forms.get("form") or member_form(request, instance=member)
    form_1 = forms.get("form_1") or EditGroupsForm(member=member)
    if token is None:
        token = seal(
            snapshot(
                member_form(request, instance=member), EditGroupsForm(member=member)
            )
        )
    return render(
        request,
        "edit_member_details.html",
        {
            "form": form,
            "form_1": form_1,
            "child_form": forms.get("child_form") or ChildForm(),
            "token": token,
            "conflicts": forms.get("conflicts"),
            "member_children": Relations.objects.filter(
                member_id=member.pk, relationship="Child"
            ),
            "member": member,
        },
        status=status,
    )


@login_required(login_url="/", redirect_field_name="next")
@transaction.atomic
def edit_details(request, member_id):
    """Edit a Member by id, and add children to them."""
    members = own_branch(request, Member.objects.all())
    if request.method == "POST":
        members = members.select_for_update()  # one save at a time per member
    member = get_object_or_404(members, member_id=member_id)

    if request.method != "POST":
        return edit_page(request, member)

    if "add_child" in request.POST:
        child_form = ChildForm(request.POST)
        if not child_form.is_valid():
            return edit_page(request, member, child_form=child_form)
        child = child_form.cleaned_data
        Relations.objects.create(
            f_name=child["child_first_name"],
            l_name=child["child_other_name"],
            phone_number=child["child_phone_number"],
            is_member=child["child_is_member"],
            relationship="Child",
            member_id=member_id,
        )
        name = f"{child['child_first_name']} {child['child_other_name']}"
        record_change(request, member, "Added a child", [("Child", "blank", name)])
        messages.success(request, "Child added.")
        return redirect("edit_member", member_id=member_id)

    saved = snapshot(
        member_form(request, instance=member), EditGroupsForm(member=member)
    )
    form = member_form(request, request.POST, instance=member)
    form_1 = EditGroupsForm(request.POST, member=member)
    token = request.POST.get("token", "")
    if not (form.is_valid() and form_1.is_valid()):
        return edit_page(request, member, token, form=form, form_1=form_1)

    entered = {**form.cleaned_data, **form_1.cleaned_data}
    fields = {**form.fields, **form_1.fields}
    opened = unseal(token)
    theirs = [n for n in fields if opened is None or opened.get(n) != saved[n]]
    if theirs:
        # Someone saved this member after the page was opened. Show the latest
        # details with this person's own changes on top, and let them check.
        start = saved if opened is None else opened
        mine = {n: v for n, v in entered.items() if plain(v) != start.get(n)}
        member = Member.objects.get(pk=member.pk)
        conflicts = [
            (
                fields[n].label,
                readable(fields[n], saved[n]),
                readable(fields[n], plain(mine[n]))
                if n in mine and plain(mine[n]) != saved[n]
                else None,
            )
            for n in theirs
            if opened is not None
        ]
        return edit_page(
            request,
            member,
            status=409,
            form=member_form(request, instance=member, initial=mine),
            form_1=EditGroupsForm(member=member, initial=mine),
            conflicts=conflicts or [("This page was out of date", "", None)],
        )

    changes = [
        (fields[n].label, readable(fields[n], saved[n]), readable(fields[n], plain(v)))
        for n, v in entered.items()
        if plain(v) != saved[n]
    ]
    if changes:
        form.save()
        form_1.save()
        record_change(request, member, "Edited details", changes)
    messages.success(request, "Member details saved.")
    return redirect("print_preview", member_id=member_id)


# Step 6: Mother Details


from django.shortcuts import render
from .models import Member


@login_required(login_url="/", redirect_field_name="next")
def members_without_images(request):
    members = own_branch(request, Member.objects.filter(member_image__isnull=True))
    return render(request, "members_without_images.html", {"members": members})


from django.shortcuts import get_object_or_404, redirect
from .forms import MemberImageUploadForm


@login_required(login_url="/", redirect_field_name="next")
def upload_member_image(request, member_id):
    member = get_object_or_404(own_branch(request, Member.objects.all()), member_id=member_id)

    if request.method == "POST":
        form = MemberImageUploadForm(request.POST, request.FILES, instance=member)
        if form.is_valid():
            # Only the photo, so a slow upload can't undo someone else's edit
            member.save(update_fields=["member_image"])
            record_change(request, member, "Changed the photo")
            messages.success(request, f"Photo saved for {member.f_name} {member.l_name}.")
            if "members_without_images" in pages_for(request.user):
                return redirect("members_without_images")
            return redirect("dashboard")
    else:
        form = MemberImageUploadForm(instance=member)

    return render(request, "upload_member_image.html", {"form": form, "member": member})


from .forms import MemberSearchForm


@login_required(login_url="/", redirect_field_name="next")
def member_form_view(request):
    """Search page. The results show under the search box."""
    form = MemberSearchForm(request.GET or None)
    members = None
    if form.is_bound and form.is_valid():
        f_name, l_name, phone = (
            form.cleaned_data[k].strip() for k in ("f_name", "l_name", "phone_num")
        )
        query = Q()
        if f_name:
            query |= Q(f_name__iexact=f_name)
        if l_name:
            query |= Q(l_name__iexact=l_name)
        if phone:
            query |= Q(phone_number=phone)
        if query:
            members = own_branch(request, Member.objects.filter(query)).order_by("f_name", "l_name")
        else:
            form.add_error(None, "Enter a surname, other names or a phone number.")
    return render(request, "get_user_form.html", {"form": form, "members": members})


from django.http import HttpResponse


@login_required(login_url="/", redirect_field_name="next")
def print_view(request, member_id):
    member = get_object_or_404(own_branch(request, Member.objects.all()), member_id=member_id)
    history = MemberChange.objects.filter(member_id=member.pk)[:20]
    return render(request, "print_view.html", {"member": member, "history": history})

    # Handle member not found


@login_required(login_url="/", redirect_field_name="next")
def users_search_view(request, f_name, l_name, phone_num):
    """Old search address: send it to the search page."""
    values = {"f_name": f_name, "l_name": l_name, "phone_num": phone_num}
    query = urlencode({k: v for k, v in values.items() if v != "none"})
    return redirect(f"{reverse('member_form_view')}?{query}")


from django.http import HttpResponse
from django.shortcuts import render, get_object_or_404
from .models import Member
from .utils import print_pdf  # Import the utility function


@login_required(login_url="/", redirect_field_name="next")
def download_pdf(request, member_id):
    member = get_object_or_404(own_branch(request, Member.objects.all()), member_id=member_id)
    output_path = print_pdf(member_id)
    if not output_path:
        messages.error(request, "The PDF could not be created. Please try again.")
        if "print_preview" not in pages_for(request.user):
            return redirect("to_print")
        return redirect("print_preview", member_id=member_id)

    with open(output_path, "rb") as pdf_file:
        response = HttpResponse(pdf_file.read(), content_type="application/pdf")
    os.remove(output_path)  # don't leave personal details on the server
    response["Content-Disposition"] = f'attachment; filename="member_{member_id}.pdf"'
    Member.objects.filter(pk=member.pk).update(is_printed=True)
    return response


def church_id(id_):
    len_ = str(id_)
    if len(len_) < 6:
        l = len_.zfill(6)
    else:
        l = len_
    return f"GCOP-{l}"


@login_required(login_url="/", redirect_field_name="next")
def card_details(request, member_id):
    member = get_object_or_404(own_branch(request, Member.objects.all()), member_id=member_id)

    qr = qrcode.QRCode(version=1, box_size=10, border=1)
    qr.add_data(church_id(member_id))
    qr.make(fit=True)
    buffer = BytesIO()
    qr.make_image(fill="black", back_color="white").save(buffer, format="PNG")

    return render(
        request,
        "card_details.html",
        {
            "member": member,
            "church_branch": member.church_branch.branch_name if member.church_branch else "",
            "qr_code": base64.b64encode(buffer.getvalue()).decode(),
            "church_id": church_id(member_id),
            "name": " . ".join(f"{member.f_name} {member.l_name}".split()),
            "f_id": " . ".join(
                [member_id.zfill(6)[i : i + 2] for i in range(0, 6, 2)]
            ),
        },
    )


# except Exception as e:
#     return HttpResponse("Member not found.", status=404)


@login_required(login_url="/", redirect_field_name="next")
def to_print(request):
    members = own_branch(
        request, Member.objects.filter(is_printed=False, member_image__isnull=False)
    )

    return render(request, "to_print.html", {"members": members})


@login_required(login_url="/", redirect_field_name="next")
def qr_code(request):
    return render(request, "qr_scanner.html")


from django.http import JsonResponse
import json


@login_required(login_url="/", redirect_field_name="next")
def check_id(request):
    if request.method != "POST":
        return JsonResponse({"error": "Invalid request method"}, status=405)
    try:
        scanned_id = json.loads(request.body).get("id")
    except (ValueError, AttributeError):
        return JsonResponse({"error": "Invalid JSON format"}, status=400)

    person = Member.objects.filter(church_id=scanned_id).first()
    if not person:
        # Older registrations have no stored church_id; the card number
        # is always GCOP- followed by the member ID
        match = re.fullmatch(r"GCOP-(\d{6,9})", str(scanned_id))
        if match:
            person = Member.objects.filter(
                church_id__isnull=True, member_id=int(match[1])
            ).first()
    if not person:
        return JsonResponse({"exists": False})

    with transaction.atomic():
        # Lock the member so scans on two devices are handled one after the other
        Member.objects.select_for_update().get(pk=person.pk)
        already_registered = Attendance.objects.filter(
            member=person, scanned_at__date=timezone.localdate()
        ).exists()
        if not already_registered:
            Attendance.objects.create(member=person)

    return JsonResponse(
        {
            "exists": True,
            "message": "Member has already been registered today"
            if already_registered
            else "Attendance recorded successfully",
            "first_name": person.f_name,
            "last_name": person.l_name,
        }
    )


from django.utils import timezone
from django.shortcuts import render
from django.http import HttpResponse
from datetime import datetime


def attendance_page(request, model, title, all_branches):
    today = timezone.localdate()
    rows = []
    for record in (
        own_branch(request, model.objects.filter(scanned_at__date=today), "member__church_branch")
        .select_related("member")
        .order_by("scanned_at")
    ):
        rows.append(
            {
                "name": f"{record.member.f_name} {record.member.l_name}",
                "gender": (record.member.gender or "").strip().lower(),
                "time": record.scanned_at,
            }
        )
    return render(
        request,
        "attendance.html",
        {
            "title": title,
            "all_branches": all_branches,
            "members": rows,
            "total_members": len(rows),
            "male_count": sum(r["gender"] == "male" for r in rows),
            "female_count": sum(r["gender"] == "female" for r in rows),
            "today": today,
        },
    )


@login_required(login_url="/", redirect_field_name="next")
def attendance(request):
    return attendance_page(request, Attendance, "Attendance today", True)


@login_required(login_url="/", redirect_field_name="next")
def attendance_mercy_temple(request):
    return attendance_page(
        request, AttendanceMercyTemple, "Mercy Temple attendance today", False
    )


@login_required(login_url="/", redirect_field_name="next")
def print_attendance(request):
    # Generate a PDF of today's attendance and return as attachment
    today = timezone.localdate()

    records = own_branch(
        request, Attendance.objects.filter(scanned_at__date=today), "member__church_branch"
    ).select_related("member")
    if not records.exists():
        messages.info(request, "Nobody has checked in today, so there is nothing to print.")
        return redirect("attendance")

    pdf = ChurchPDF()
    pdf.set_auto_page_break(auto=True, margin=15)
    pdf.add_page()

    # Title
    pdf.set_font("DejaVu", "B", 16)
    pdf.cell(0, 10, f"Attendance Record - {today}", ln=True, align="C")
    pdf.ln(6)

    # Table header
    pdf.set_font("DejaVu", "B", 12)
    pdf.cell(90, 10, "Name", border=1)
    pdf.cell(40, 10, "Time ", border=1)
    pdf.cell(40, 10, "Gender", border=1)
    pdf.ln()

    # Table rows
    pdf.set_font("DejaVu", size=11)
    for r in records:
        name = f"{r.member.f_name} {r.member.l_name}"
        time_only = r.scanned_at.strftime("%I:%M %p")
        gender = (r.member.gender or "").capitalize()

        pdf.cell(90, 8, pdf.fit(name, 90), border=1)
        pdf.cell(40, 8, time_only, border=1)
        pdf.cell(40, 8, gender, border=1)
        pdf.ln()

    # Output PDF to bytes
    pdf_bytes = pdf.output(dest="S").encode("latin-1")

    resp = HttpResponse(pdf_bytes, content_type="application/pdf")
    resp["Content-Disposition"] = f'attachment; filename="attendance_{today}.pdf"'
    return resp


def show_list(request, form, table, about, page):
    """The preview page, or the same list as a file."""
    page |= {"form": form, "about": about}
    if form.is_valid():
        headings, rows = table()
        filters = form.filters()
        kind = request.GET.get("download") if page.get("can_download", True) else None
        if rows and kind in ("pdf", "xlsx"):
            make, content_type = {
                "pdf": (lists.pdf, "application/pdf"),
                "xlsx": (lists.excel, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
            }[kind]
            reply = HttpResponse(make(headings, rows, filters, about), content_type=content_type)
            reply["Content-Disposition"] = f'attachment; filename="{lists.file_name(filters, kind, about)}"'
            return reply
        page |= {
            "headings": headings, "total": len(rows), "description": lists.describe(filters),
            "rows": [[lists.shown(v) for v in row] for row in rows[:100]],
        }
    return render(request, "member_list.html", page)


@never_cache
@login_required(login_url="/", redirect_field_name="next")
def member_list(request):
    form = lists.MemberListForm(request.GET or {"columns": lists.USUAL_COLUMNS, "sort": "name"},
                                branches=branches_for(request.user, "member_list"))
    return show_list(request, form, lambda: lists.table(form, lists.find_members(form)), "member", {
        "simple": [form[n] for n in ("gender", "marital", "baptised", "age_from", "age_to", "sort")],
        "ticked": [form[n] for n in ("branch", "group", "columns")],
    })


@never_cache
@login_required(login_url="/", redirect_field_name="next")
def attendance_list(request):
    form = absences.AttendanceListForm(request.GET or {
        "when": "week", "day": timezone.localdate(), "columns": absences.USUAL_COLUMNS, "sort": "name", "least": 1},
        branches=branches_for(request.user, "attendance_list"))
    page = {
        "can_download": "attendance_list_files" in pages_for(request.user),
        "simple": [form[n] for n in ("when", "day", "year", "start", "end", "who", "away", "often", "sort")],
        "more": [form[n] for n in ("weekday", "time_from", "time_to", "least", "gender", "marital", "baptised",
                                   "age_from", "age_to")],
        "ticked": [form[n] for n in ("branch", "group", "columns")],
        "shortcuts": absences.shortcuts(),
    }

    def table():
        people, page["summary"] = absences.find_people(form)
        return lists.table(form, people, absences.COLUMNS)

    return show_list(request, form, table, "attendance", page)


def total_members(request):
    total = Member.objects.count()
    return HttpResponse(f"Total Members: {total}")


def members_registered_this_month(request):
    today = timezone.now()
    month_start = today.replace(day=1)
    count = Member.objects.filter(date_registered__gte=month_start).count()
    return HttpResponse(f"Members registered this month: {count}")

def members_present_today(request):
    today = timezone.localdate()
    count = Attendance.objects.filter(scanned_at__date=today).count()
    return HttpResponse(f"Members present today: {count}")


