"""Main checks for the app. Run: python manage.py test

They use an empty test database on this computer, never your real data.
"""
import io
import json
import re
import threading
from datetime import timedelta
from unittest import mock

import cloudinary
from dateutil.relativedelta import relativedelta
from django.contrib.admin.models import LogEntry
from django.contrib.auth.models import Group, Permission, User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection
from django.test import Client, TestCase, TransactionTestCase, override_settings
from django.urls import resolve, reverse
from django.utils import timezone
from openpyxl import load_workbook
from PIL import Image

from . import access, attendance_list, member_list, online
from .auth import MAX_ATTEMPTS
from .models import (
    Attendance, Branches, ChurchPositions, Groups, Joinedgroups, LoginAttempt, Member,
    MemberChange, Relations,
)
from .urls import urlpatterns

REGISTRANTS = "2 REGISTRANTS(ADD MEMBERS ONLY)"
PHOTOS = "2 ADDING IMAGES GROUP"
DETAILS = "3 DETIALS EDIT"
FAST = override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])


class Data:
    def setUp(self):
        self.branch = Branches.objects.create(branch_name="Mercy Temple")
        for number, name in ((3, "Church Choir"), (5, "Ushers"), (15, "Media")):
            Groups.objects.create(group_id=number, group_name=name)
        self.member = Member.objects.create(
            f_name="Mensah", l_name="Ama", phone_number="0201", gender="female",
            marital_status="single", hometown="Kumasi", occupation="Trader",
            welfare_card_num="W1", tithe_card_num="T1", church_branch=self.branch,
            church_id="GCOP-000001", baptism_status=True,
        )
        for number in (3, 5):
            Joinedgroups.objects.create(member=self.member, group_id=number)

    def user(self, name, *groups, **extra):
        user = User.objects.create_user(name, password="right-pass", first_name=name, **extra)
        user.groups.set([Group.objects.get_or_create(name=g)[0] for g in groups])
        client = Client(raise_request_exception=False)
        client.force_login(user)
        return client

    def together(self, action, times):
        """Run action(i) in several threads at the same moment."""
        barrier, results = threading.Barrier(times), [None] * times

        def run(i):
            barrier.wait()
            try:
                results[i] = action(i)
            finally:
                connection.close()

        threads = [threading.Thread(target=run, args=(i,)) for i in range(times)]
        [t.start() for t in threads]
        [t.join() for t in threads]
        return results


def answers(name="Kofi", children=2, relatives=1, **changes):
    data = dict(
        first_name=name, other_name="Test", date_of_birth="1990-01-01", phone="", address="GA-1",
        hometown="Accra", gender="male", baptism="True", baptist_at_gcop="False", history="x",
        marital_status="married", number_of_children=children, number_of_survivors=relatives,
        parent_status="Both", church_branch="Mercy Temple", group_name=["3", "5"],
        position="Usher, Elder", token="t",
    )
    for who in ("spouse", "father", "mother"):
        data |= {f"{who}_first_name": name + who, f"{who}_other_name": "x",
                 f"{who}_phone_number": "1", f"{who}_is_member": "False"}
    parts = [("child", "child", children), ("relative", "survivor", relatives)]
    for prefix, field, number in parts:
        for i in range(1, number + 1):
            data |= {f"{prefix}-{i}-{field}_first_name": f"{name}{field}{i}",
                     f"{prefix}-{i}-{field}_other_name": "x",
                     f"{prefix}-{i}-{field}_is_member": "True"}
    if relatives:
        data |= {f"relative-{i}-survivor_relation": "aunty" for i in range(1, relatives + 1)}
    return data | changes


@FAST
class LoginTests(Data, TestCase):
    def login(self, password, name="ama", url="/"):
        return self.client.post(url, {"username": name, "password": password})

    def test_guessing_is_stopped(self):
        self.user("ama")
        for _ in range(MAX_ATTEMPTS - 1):
            self.assertEqual(self.login("wrong").status_code, 403)
        self.assertContains(self.login("wrong"), "Too many wrong passwords", status_code=429)
        self.assertEqual(self.login("right-pass").status_code, 429)
        self.assertEqual(self.login("right-pass", name="AMA").status_code, 429)
        LoginAttempt.objects.update(attempted_at="2020-01-01T00:00Z")  # the wait is over
        self.assertRedirects(self.login("right-pass"), "/dashboard/")

    def test_admin_login_has_the_same_limit(self):
        self.user("boss", is_staff=True, is_superuser=True)
        for _ in range(MAX_ATTEMPTS):
            self.login("wrong", "boss", "/admin/login/")
        self.login("right-pass", "boss", "/admin/login/")
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_success_clears_the_count(self):
        self.user("ama")
        for _ in range(3):
            self.login("wrong")
        self.login("right-pass")
        self.assertEqual(LoginAttempt.objects.count(), 0)

    def test_does_not_send_people_to_other_sites(self):
        self.user("ama")
        reply = self.client.post(
            "/", {"username": "ama", "password": "right-pass", "next": "https://evil.example"}
        )
        self.assertEqual(reply["Location"], "/dashboard/")

    def test_out_of_date_login_page_is_refreshed(self):
        """Safari may show an old copy, whose token no longer matches the cookie."""
        self.user("ama")
        browser = Client(enforce_csrf_checks=True)

        def token(page):
            return re.search(r'csrfmiddlewaretoken" value="(\w+)"', page.content.decode())[1]

        def send(value, url="/"):
            return browser.post(url, {"username": "ama", "password": "right-pass",
                                      "next": "/user_form", "csrfmiddlewaretoken": value})

        page = browser.get("/")
        self.assertIn("no-store", page["Cache-Control"])
        old = token(page)
        browser.cookies.clear()
        browser.get("/")  # a newer cookie
        reply = send(old)
        self.assertEqual(reply["Location"], "/?expired=1&next=%2Fuser_form")
        self.assertNotIn("_auth_user_id", browser.session)
        self.assertEqual(send(old, "/user_form").status_code, 403)  # other pages still refuse
        page = browser.get(reply["Location"])
        self.assertContains(page, "login page was out of date")
        self.assertEqual(send(token(page))["Location"], "/user_form")


@FAST
class AccessTests(Data, TestCase):
    def address(self, name, pattern):
        kinds = re.findall(r"<(?:\w+:)?(\w+)>", str(pattern))
        values = {"member_id": self.member.pk}
        return reverse(name, kwargs={k: values.get(k, "a") for k in kinds})

    def test_every_page_for_every_group(self):
        self.assertEqual({p.name for p in urlpatterns}, access.ALL_PAGES)
        people = {
            "nobody": ([], set()),
            "registrant": ([REGISTRANTS], access.REGISTER),
            "photos": ([PHOTOS], access.PHOTOS),
            "details": ([DETAILS], access.MEMBERS),
            "scanner": (["QR ADMINS MT"], access.ATTENDANCE),
            "two": ([REGISTRANTS, "QR ADMINS ST"], access.REGISTER | access.ATTENDANCE),
            "unknown-branch": (["Nowhere: Admin"], set()),
        }
        for role, pages in access.BRANCH_ROLES.items():
            people[role] = ([f"Mercy Temple: {role}"], pages)
        with mock.patch("cloudinary.config"):
            for name, (groups, pages) in people.items():
                client = self.user(name, *groups)
                for p in urlpatterns:
                    if p.name == "login_":
                        continue
                    status = client.get(self.address(p.name, p.pattern)).status_code
                    with self.subTest(person=name, page=p.name):
                        self.assertEqual(status != 403, p.name in pages | access.EVERYONE)
                        self.assertLess(status, 500)

    def test_branch_groups_stay_in_their_branch(self):
        other = Branches.objects.create(branch_name="Shalom Temple")
        far = Member.objects.create(f_name="Faraway", l_name="Esi", phone_number="0999", church_branch=other,
                                    church_id="GCOP-000999", member_image="x", gender="male")
        far_no_photo = Member.objects.create(f_name="Farphoto", l_name="Yaw", church_branch=other)
        Member.objects.filter(pk=self.member.pk).update(member_image="x")
        near_no_photo = Member.objects.create(f_name="Nearphoto", l_name="Yaw", church_branch=self.branch)
        nowhere = Member.objects.create(f_name="Farbranchless", l_name="Kojo")
        for m in (self.member, far, nowhere):
            Attendance.objects.create(member=m)
        MT = "Mercy Temple: "
        admin = self.user("adm", MT + "Admin")
        with mock.patch("cloudinary.config"):
            pages = ["/dashboard/", "/members-without-images/", "/to-print/", "/member-list/", "/attendance-today/",
                     "/attendance-list/", "/attendance-list/?when=all&columns=surname",
                     "/search_member/?f_name=Faraway&l_name=&phone_num=0999"]
            for url in pages:
                with self.subTest(url=url):
                    page = admin.get(url)
                    self.assertEqual(page.status_code, 200)
                    text = re.sub(r'value="[^"]*"', "", page.content.decode())  # the search box repeats the search
                    self.assertNotRegex(text, "Faraway|Farphoto|Farbranchless|Shalom")
            for url in ("/dashboard/", "/to-print/", "/member-list/", "/attendance-today/", "/attendance-list/"):
                self.assertContains(admin.get(url), "Mensah")
            self.assertContains(admin.get("/members-without-images/"), near_no_photo.f_name)
            page = admin.get("/dashboard/").context
            self.assertEqual((page["members_count"], page["present_count"], page["new_count"]), (2, 1, 2))
            for m in (far, far_no_photo, nowhere):
                for url in (f"/print_preview/{m.pk}", f"/members/{m.pk}/edit/", f"/download-pdf/{m.pk}/",
                            f"/card_details/{m.pk}", f"/upload-member-image/{m.pk}/"):
                    with self.subTest(url=url):
                        self.assertEqual(admin.get(url).status_code, 404)
                        self.assertIn(admin.post(url).status_code, (404, 405))
            # Asking for another branch in the address does not work
            page = admin.get(f"/member-list/?columns=surname&branch={other.pk}&download=xlsx")
            self.assertNotContains(page, "Faraway")
            self.assertTrue(page.context["form"].errors)
            files = [load_workbook(io.BytesIO(admin.get(u + "?columns=surname&when=all&download=xlsx").content)).active
                     for u in ("/member-list/", "/attendance-list/")]
            for sheet in files:
                text = str([[c.value for c in row] for row in sheet.rows])
                self.assertIn("Mensah", text)
                self.assertIn("Church branch: Mercy Temple", text)
                self.assertNotRegex(text, "Far|Shalom")
            with mock.patch("GCOP_.views.ChurchPDF.cell") as cell:
                with mock.patch("GCOP_.views.ChurchPDF.output", return_value=""):
                    admin.get(reverse("print_attendance"))
            self.assertIn("Mensah", str(cell.mock_calls))
            self.assertNotIn("Far", str(cell.mock_calls))

        # Members can't be registered in, or moved to, another branch
        reg = self.user("breg", MT + "Registrants")
        reply = reg.post("/user_form", answers(church_branch="Shalom Temple"))
        self.assertIn("church_branch", reply.json()["errors"])
        self.assertEqual(reg.post("/user_form", answers()).status_code, 200)
        editor = self.user("bed", MT + "Details edit")
        self.assertNotContains(editor.get(f"/members/{self.member.pk}/edit/"), "Shalom")
        for wrong in (other.pk, ""):
            url = f"/members/{self.member.pk}/edit/"
            context = editor.get(url).context
            data = {f.html_name: f.value() or "" for form in (context["form"], context["form_1"]) for f in form}
            editor.post(url, {**data, "token": context["token"], "church_branch": wrong, "save_member": "true"})
            self.member.refresh_from_db()
            self.assertEqual(self.member.church_branch, self.branch)
        editor.post(url, {**data, "token": context["token"], "church_branch": self.branch.pk, "hometown": "Tema"})
        self.member.refresh_from_db()
        self.assertEqual(self.member.hometown, "Tema")

        # Looking only: no download
        viewer = self.user("view", MT + "Attendance list only")
        page = viewer.get("/attendance-list/?columns=surname&when=all&download=pdf")
        self.assertContains(page, "Mensah")
        self.assertNotContains(page, "Download")
        self.assertNotContains(viewer.get("/dashboard/"), "Mensah")

        # Two branches, and one of the older groups that cover every branch
        both = self.user("both", MT + "Details edit", "Shalom Temple: Attendance list only")
        self.assertNotContains(both.get("/member-list/"), "Faraway")
        self.assertContains(both.get("/attendance-list/?columns=surname&when=all"), "Faraway")
        self.assertContains(self.user("old", MT + "Details edit", DETAILS).get("/member-list/"), "Faraway")

    def tick(self, client, person, pages, branches, **changes):
        """Saves the person's page in the Admin area with these boxes ticked."""
        url = f"/admin/auth/user/{person.pk}/change/"
        form = client.get(url).context["adminform"].form
        data = {f.html_name: f.value() for f in form if f.name not in ("last_login", "date_joined", "password")}
        data = {k: v for k, v in data.items() if v not in (None, False)}
        data |= {"date_joined_0": "2026-01-01", "date_joined_1": "10:00:00"}
        return client.post(url, {**data, "app_pages": pages, "app_branches": branches, **changes})

    def test_every_page_tick(self):
        """Each box opens its pages, and nothing on them leads to a blocked page."""
        boss = self.user("boss", is_staff=True, is_superuser=True)
        Member.objects.create(f_name="Withphoto", l_name="Esi", member_image="x", church_branch=self.branch)
        Attendance.objects.create(member=self.member)
        with mock.patch("cloudinary.config"):
            for task, (_, pages) in access.TASKS.items():
                client = self.user(task)
                person = User.objects.get(username=task)
                self.assertEqual(self.tick(boss, person, [task], [self.branch.pk]).status_code, 302)
                allowed = pages | access.EVERYONE
                for p in urlpatterns:
                    if p.name == "login_":
                        continue
                    reply = client.get(self.address(p.name, p.pattern))
                    with self.subTest(task=task, page=p.name):
                        self.assertEqual(reply.status_code != 403, p.name in allowed)
                        self.assertLess(reply.status_code, 500)
                    if reply.status_code == 200 and "html" in reply["Content-Type"]:
                        for link in set(re.findall(r'<a [^>]*href="(/[^"]*)"', reply.content.decode())):
                            with self.subTest(task=task, page=p.name, link=link):
                                self.assertIn(resolve(link.split("?")[0]).url_name, allowed)
                self.assertEqual(self.tick(boss, person, [], []).status_code, 302)
                self.assertEqual(access.pages_for(User.objects.get(pk=person.pk)), access.EVERYONE)

    def test_page_ticks_and_branches(self):
        other = Branches.objects.create(branch_name="Shalom Temple")
        Member.objects.create(f_name="Faraway", l_name="Esi", church_branch=other)
        boss = self.user("boss", is_staff=True, is_superuser=True)
        client = self.user("kofi", "Mercy Temple: Registrants")
        kofi = User.objects.get(username="kofi")
        plain_one = Permission.objects.get(codename="view_member")
        kofi.user_permissions.add(plain_one)
        self.assertEqual(client.get("/member-list/").status_code, 403)  # Django's own permission opens nothing

        def branches(page):
            return access.branches_for(User.objects.get(pk=kofi.pk), page)

        self.tick(boss, kofi, ["member_list"], [self.branch.pk])
        page = client.get("/member-list/")
        self.assertContains(page, "Mensah")
        self.assertNotContains(page, "Faraway")
        self.assertEqual(client.get("/dashboard/").context["members_count"], 1)
        # The group still works, the ticks don't widen it, and the other permission is kept
        self.tick(boss, kofi, ["member_list"], [other.pk])
        self.assertEqual((branches("user_form"), branches("member_list")), ({self.branch.pk}, {other.pk}))
        self.assertIn(plain_one, kofi.user_permissions.all())
        self.tick(boss, kofi, ["member_list"], ["all", other.pk])
        self.assertEqual((branches("user_form"), branches("member_list")), ({self.branch.pk}, None))
        self.assertContains(client.get("/member-list/"), "Faraway")

        self.assertNotIn("User permissions", str([e.get_change_message() for e in LogEntry.objects.all()]))

        # The boxes show what was saved, and are not repeated among Django's permissions
        page = boss.get(f"/admin/auth/user/{kofi.pk}/change/")
        self.assertRegex(page.content.decode(), r'value="member_list"[^>]*checked')
        self.assertNotContains(page, "Open page: ")
        self.assertNotContains(boss.get("/admin/auth/group/add/"), "Open page: ")

        # Half an answer is refused and changes nothing
        self.assertContains(self.tick(boss, kofi, ["find"], []), "Tick at least one branch")
        self.assertContains(self.tick(boss, kofi, [], ["all"]), "Tick at least one page")
        self.assertEqual(self.tick(boss, kofi, ["nonsense"], ["all"]).status_code, 200)
        self.assertIsNone(branches("member_list"))

        # A deleted branch leaves nobody to see, not everybody
        self.tick(boss, kofi, ["member_list"], [other.pk])
        Member.objects.filter(church_branch=other).delete()
        other.delete()
        page = client.get("/member-list/")
        self.assertEqual(page.status_code, 200)
        self.assertNotContains(page, "Mensah")

        # Staff who may only look at accounts can open the page but not change it
        looker = self.user("looker", is_staff=True)
        User.objects.get(username="looker").user_permissions.add(Permission.objects.get(codename="view_user"))
        self.assertEqual(looker.get(f"/admin/auth/user/{kofi.pk}/change/").status_code, 200)
        self.assertEqual(looker.post(f"/admin/auth/user/{kofi.pk}/change/", {"app_pages": "find"}).status_code, 403)
        # New accounts can still be added
        self.assertEqual(boss.post("/admin/auth/user/add/", {
            "username": "newone", "usable_password": "true", "password1": "Zx9-kente-88", "password2": "Zx9-kente-88",
        }).status_code, 302)

    def test_branch_groups_follow_the_branches(self):
        def names():
            return {n for n in Group.objects.values_list("name", flat=True) if ": " in n}

        self.assertEqual(names(), {f"Mercy Temple: {r}" for r in access.BRANCH_ROLES})
        client = self.user("reg", "Mercy Temple: Registrants")
        self.branch.branch_name = "Grace  Temple"
        self.branch.save()
        self.assertEqual(names(), {f"Grace Temple: {r}" for r in access.BRANCH_ROLES})
        self.assertEqual(client.get("/user_form").status_code, 200)

    def test_logged_out_people_see_only_the_login_page(self):
        for p in urlpatterns:
            if p.name != "login_":
                with self.subTest(page=p.name):
                    reply = self.client.get(self.address(p.name, p.pattern))
                    self.assertTrue(reply["Location"].startswith("/?next="))

    def test_admin_hides_password_hashes_and_sessions(self):
        boss = self.user("boss", is_staff=True, is_superuser=True)
        for name in ("authuser", "djangosession", "authuserusers", "loginattempt"):
            self.assertEqual(boss.get(f"/admin/GCOP_/{name}/").status_code, 404)
        self.assertEqual(boss.get("/admin/auth/user/").status_code, 200)
        page = boss.get(f"/admin/auth/user/{User.objects.get(username='boss').pk}/change/")
        self.assertNotContains(page, User.objects.get(username="boss").password)


@FAST
class RegistrationTests(Data, TransactionTestCase):
    def test_saves_everything(self):
        client = self.user("reg", REGISTRANTS)
        reply = client.post("/user_form", answers())
        member = Member.objects.get(f_name="Kofi")
        self.assertEqual(reply.json()["url"], f"/registration-complete/{member.pk}/")
        self.assertEqual(Relations.objects.filter(member_id=member.pk).count(), 6)
        self.assertEqual(Joinedgroups.objects.filter(member=member).count(), 2)
        self.assertEqual(ChurchPositions.objects.filter(member=member).count(), 2)
        self.assertEqual(member.church_id, f"GCOP-{member.pk:06d}")
        self.assertIsNone(member.phone_number)
        self.assertEqual(MemberChange.objects.get().changed_by, "reg")

    def test_missing_answer_or_used_phone_saves_nothing(self):
        client = self.user("reg", REGISTRANTS)
        bad = answers()
        del bad["child-2-child_first_name"]
        self.assertIn("child-2-child_first_name", client.post("/user_form", bad).json()["errors"])
        reply = client.post("/user_form", answers(phone="0201"))
        self.assertEqual(reply.status_code, 409)
        self.assertIn("phone", reply.json()["errors"])
        self.assertEqual((Member.objects.count(), Relations.objects.count()), (1, 0))

    def test_same_form_sent_many_times_saves_once(self):
        first = self.user("reg", REGISTRANTS)

        def send(_):
            client = Client()
            client.cookies = first.cookies.copy()
            return client.post("/user_form", answers()).json()["url"]

        self.assertEqual(len(set(self.together(send, 8))), 1)
        self.assertEqual(Member.objects.filter(f_name="Kofi").count(), 1)

    def test_many_people_at_once_are_not_mixed_up(self):
        clients = [self.user(f"reg{i}", REGISTRANTS) for i in range(8)]
        codes = self.together(
            lambda i: clients[i].post("/user_form", answers(f"P{i}-")).status_code, 8
        )
        self.assertEqual(codes, [200] * 8)
        for member in Member.objects.filter(f_name__startswith="P"):
            for relative in Relations.objects.filter(member_id=member.pk):
                self.assertTrue(relative.f_name.startswith(member.f_name))


@FAST
class EditTests(Data, TestCase):
    def setUp(self):
        super().setUp()
        self.url = f"/members/{self.member.pk}/edit/"
        self.ann, self.ben = self.user("ann", DETAILS), self.user("ben", DETAILS)

    def opened(self, client, reply=None):
        """The edit form's values, as the browser would send them back."""
        context = (reply or client.get(self.url)).context
        data = {"token": context["token"], "save_member": "true"}
        for form in (context["form"], context["form_1"]):
            for field in form:
                value = field.value()
                data[field.html_name] = "" if value is None else value
        return data

    def groups(self):
        rows = Joinedgroups.objects.filter(member=self.member)
        return sorted(rows.values_list("group_id", flat=True))

    def test_saving_without_changes_loses_nothing(self):
        before = Member.objects.filter(pk=self.member.pk).values().get()
        rows = list(Joinedgroups.objects.values_list("pk", flat=True))
        self.assertEqual(self.ann.post(self.url, self.opened(self.ann)).status_code, 302)
        self.assertEqual(Member.objects.filter(pk=self.member.pk).values().get(), before)
        self.assertEqual(list(Joinedgroups.objects.values_list("pk", flat=True)), rows)
        self.assertEqual(MemberChange.objects.count(), 0)

    def test_all_groups_can_be_edited(self):
        page = self.ann.get(self.url).content.decode()
        self.assertEqual(len(re.findall(r'name="groups"[^>]*checked', page)), 2)
        self.ann.post(self.url, {**self.opened(self.ann), "groups": ["5", "15"]})
        self.assertEqual(self.groups(), [5, 15])
        self.assertEqual(
            MemberChange.objects.get().changes,
            [["Groups joined", "Church Choir, Ushers", "Media, Ushers"]],
        )
        data = self.opened(self.ann)
        del data["groups"]
        self.ann.post(self.url, data)
        self.assertEqual(self.groups(), [])

    def test_two_people_do_not_overwrite_each_other(self):
        ann, ben = self.opened(self.ann), self.opened(self.ben)
        self.ann.post(self.url, {**ann, "hometown": "Tema", "groups": ["3"]})
        reply = self.ben.post(self.url, {**ben, "occupation": "Teacher"})
        self.assertContains(reply, "someone else changed", status_code=409)
        self.member.refresh_from_db()
        self.assertEqual(self.member.occupation, "Trader")
        self.ben.post(self.url, self.opened(self.ben, reply))
        self.member.refresh_from_db()
        self.assertEqual((self.member.hometown, self.member.occupation), ("Tema", "Teacher"))
        self.assertEqual(self.groups(), [3])


@FAST
class DeceasedTests(Data, TestCase):
    def setUp(self):
        super().setUp()
        self.boss = self.user("boss", is_staff=True, is_superuser=True)
        self.url = f"/members/{self.member.pk}/edit/"
        self.today = timezone.localdate()

    def save(self, **changes):
        context = self.boss.get(self.url).context
        data = {f.html_name: "" if f.value() is None else f.value()
                for form in (context["form"], context["form_1"]) for f in form}
        reply = self.boss.post(self.url, {**data, "token": context["token"], "save_member": "true", **changes})
        self.member.refresh_from_db()
        return reply

    def test_marked_on_the_edit_page(self):
        self.assertIs(self.member.is_deceased, False)
        self.assertEqual(self.save(is_deceased="True").status_code, 302)  # the date is optional
        self.assertEqual((self.member.is_deceased, self.member.date_of_death), (True, None))
        self.assertEqual(MemberChange.objects.get().changes, [["Deceased?", "No", "Yes"]])
        self.assertContains(self.boss.get(f"/print_preview/{self.member.pk}"), "The date of death is not recorded")
        self.save(date_of_death="2026-05-03")
        self.assertContains(self.boss.get(f"/print_preview/{self.member.pk}"), "Died on 3 May 2026")
        self.save(is_deceased="False", date_of_death="")  # a mistake can be undone
        self.assertEqual((self.member.is_deceased, self.member.date_of_death), (False, None))

    def test_wrong_dates_are_refused(self):
        Member.objects.filter(pk=self.member.pk).update(date_of_birth="1950-01-01")
        for changes, problem in (
            ({"is_deceased": "False", "date_of_death": "2020-01-01"}, "or clear this date"),
            ({"is_deceased": "True", "date_of_death": self.today + timedelta(days=1)}, "in the future"),
            ({"is_deceased": "True", "date_of_death": "1949-12-31"}, "before the date of birth"),
        ):
            with self.subTest(problem=problem):
                self.assertContains(self.save(**changes), problem)
                self.assertEqual((self.member.is_deceased, self.member.date_of_death), (False, None))

    def test_left_out_of_everything_but_their_own_list(self):
        died = Member.objects.create(
            f_name="Gonebefore", l_name="Kofi", church_branch=self.branch, church_id="GCOP-000777",
            date_of_birth="1950-06-01", is_deceased=True, date_of_death="2020-05-31")
        Member.objects.create(f_name="Undated", l_name="Esi", church_branch=self.branch, member_image="x",
                              is_deceased=True)
        Joinedgroups.objects.create(member=died, group_id=15)
        Attendance.objects.create(member=died, scanned_at=timezone.now() - timedelta(days=7))
        with mock.patch("cloudinary.config"):
            for url in ("/dashboard/", "/member-list/", "/attendance-list/?when=all&columns=surname",
                        "/members-without-images/", "/to-print/"):
                with self.subTest(url=url):
                    page = self.boss.get(url)
                    self.assertEqual(page.status_code, 200)
                    self.assertNotRegex(page.content.decode(), "Gonebefore|Undated")
        page = self.boss.get("/dashboard/").context
        self.assertEqual((page["members_count"], page["new_count"]), (1, 1))
        charts = {c["title"]: {b["label"]: b["number"] for b in c["bars"]} for c in page["charts"]}
        self.assertEqual(charts["Living and deceased members"], {"Living": 1, "Deceased": 2})
        self.assertEqual(charts["Members by gender"], {"Female": 1})
        self.assertNotIn("Media", charts["Largest church groups"])
        self.assertEqual(sum(charts["Attendance by week"].values()), 1)  # what happened stays counted

        self.assertContains(self.boss.get("/member-list/"), 'href="/deceased-members/"')
        page = self.boss.get("/deceased-members/")
        self.assertEqual([r[1] for r in page.context["rows"]], ["Gonebefore", "Undated"])  # no date: last
        self.assertIn("69", page.context["rows"][0])  # age at death, not today's age
        self.assertContains(page, f'href="/print_preview/{died.pk}"')
        self.assertEqual(self.boss.get("/deceased-members/?columns=surname&search=undated").context["total"], 1)
        for kind, start in (("pdf", b"%PDF"), ("xlsx", b"PK")):
            reply = self.boss.get("/deceased-members/", {
                "columns": list(member_list.DECEASED_COLUMNS), "download": kind})
            self.assertTrue(reply.content.startswith(start))
            self.assertIn("GCOP-deceased_All_", reply["Content-Disposition"])

        self.assertContains(self.boss.get("/search_member/?f_name=Gonebefore"), "(deceased)")
        reply = self.boss.post("/check-id", json.dumps({"id": "GCOP-000777"}), content_type="application/json")
        self.assertTrue(reply.json()["refused"])
        self.assertEqual(Attendance.objects.filter(member=died).count(), 1)
        self.assertEqual(self.boss.get(f"/download-pdf/{died.pk}/").status_code, 200)

    def test_deceased_list_stays_in_its_branch(self):
        other = Branches.objects.create(branch_name="Shalom Temple")
        for name, branch in (("Near", self.branch), ("Faraway", other)):
            Member.objects.create(f_name=name, l_name="X", church_branch=branch, is_deceased=True)
        page = self.user("adm", "Mercy Temple: Admin").get("/deceased-members/")
        self.assertContains(page, "Near")
        self.assertNotContains(page, "Faraway")

    def test_relatives(self):
        mother, child = (Relations.objects.create(f_name=n, l_name="X", relationship=r, member_id=self.member.pk)
                         for n, r in (("Mum", "Mother"), ("Kid", "Child")))
        stranger = Relations.objects.create(f_name="Other", l_name="X", member_id=self.member.pk + 1)

        def opened():
            """What the browser would send, with the values first shown."""
            html = self.boss.get(self.url).content.decode()
            data = {"save_relatives": "true"}
            for name, value in re.findall(r'type="hidden" name="(initial-relative[^"]*)" value="([^"]*)"', html):
                data[name] = data[name.removeprefix("initial-")] = value
            for r in (mother, child):
                data.setdefault(f"relative-{r.pk}-date_of_death", "")
            self.assertEqual(data[f"initial-relative-{mother.pk}-is_deceased"], data[f"relative-{mother.pk}-is_deceased"])
            return data

        first, second = opened(), opened()
        self.boss.post(self.url, {**first, f"relative-{mother.pk}-is_deceased": "True",
                                  f"relative-{mother.pk}-date_of_death": "2001-02-03",
                                  f"relative-{stranger.pk}-is_deceased": "True"})
        self.assertEqual(MemberChange.objects.get().changes,
                         [["Mum X: Deceased?", "No", "Yes"], ["Mum X: Date of death", "blank", "2001-02-03"]])
        # A page opened before that does not undo it
        self.boss.post(self.url, {**second, f"relative-{child.pk}-is_deceased": "True"})
        for r in (mother, child, stranger):
            r.refresh_from_db()
        self.assertEqual((mother.is_deceased, child.is_deceased, stranger.is_deceased), (True, True, False))
        self.assertEqual(str(mother.date_of_death), "2001-02-03")
        reply = self.boss.post(self.url, {**opened(), f"relative-{child.pk}-is_deceased": "False",
                                          f"relative-{child.pk}-date_of_death": "2001-02-03"})
        self.assertContains(reply, "Relatives not saved")
        self.assertContains(reply, "or clear this date")

    def test_admin_area(self):
        relative = Relations.objects.create(f_name="Mum", l_name="X", member_id=self.member.pk, is_deceased=True)
        for table, row, found in (("member", self.member, 0), ("relations", relative, 1)):
            page = self.boss.get(f"/admin/GCOP_/{table}/?is_deceased__exact=1")
            self.assertEqual(page.context["cl"].result_count, found)
            url = f"/admin/GCOP_/{table}/{row.pk}/change/"
            self.assertContains(self.boss.get(url), "Date of death")
            self.assertContains(self.boss.post(url, {"date_of_death": "2020-01-01"}), "or clear this date")


@FAST
class ScanTests(Data, TransactionTestCase):
    def scan(self, client, code):
        return client.post("/check-id", json.dumps({"id": code}), content_type="application/json")

    def test_many_devices_record_one_attendance(self):
        clients = [self.user(f"qr{i}", "QR ADMINS MT") for i in range(8)]
        self.together(lambda i: self.scan(clients[i], "GCOP-000001").status_code, 8)
        self.assertEqual(Attendance.objects.count(), 1)

    def test_card_of_member_without_stored_number(self):
        Member.objects.filter(pk=self.member.pk).update(church_id=None)
        client = self.user("qr", "QR ADMINS MT")
        self.assertTrue(self.scan(client, f"GCOP-{self.member.pk:06d}").json()["exists"])
        self.assertFalse(self.scan(client, "GCOP-999999").json()["exists"])


@FAST
class PageTests(Data, TestCase):
    def setUp(self):
        super().setUp()
        self.boss = self.user("boss", is_superuser=True)

    def test_view_more_shows_every_detail(self):
        self.assertContains(self.boss.get("/search_member/?f_name=mensah"), "View more</a>")
        texts = {n: f"Value-{n}" for n in (
            "f_name", "l_name", "hometown", "phone_number", "emergency_num", "occupation", "nxt_of_kin", "history",
            "welfare_card_num", "place_of_residence", "tithe_card_num", "address", "registered_by", "church_id")}
        Member.objects.filter(pk=self.member.pk).update(
            **texts, date_of_birth="1990-01-02", date_joined="2008-06-23", is_deceased=True, date_of_death="2026-05-03")
        ChurchPositions.objects.create(member=self.member, position_name="Head usher")
        Relations.objects.create(f_name="Mum", l_name="Esi", relationship="Mother", phone_number="0555",
                                 member_id=self.member.pk, is_deceased=True, date_of_death="2001-02-03")
        Relations.objects.create(f_name="Stranger", l_name="X", member_id=self.member.pk + 1)
        page = self.boss.get(f"/print_preview/{self.member.pk}")
        for text in (*texts.values(), "Female", "Single", "Mercy Temple", "2 Jan 1990", "23 Jun 2008", "3 May 2026",
                     "Church Choir, Ushers", "Head usher", "Mum Esi", "Mother", "0555", "Yes, 3 Feb 2001"):
            with self.subTest(text=text):
                self.assertContains(page, text)
        self.assertNotContains(page, "Stranger")
        html = page.content.decode()
        self.assertLess(html.index("Mum Esi"), html.index("Download form"))  # everything comes before printing
        Member.objects.filter(pk=self.member.pk).update(**{n: None for n in texts if n not in ("f_name", "l_name")})
        self.assertContains(self.boss.get(f"/print_preview/{self.member.pk}"), "Not recorded")

    def test_visits_are_noted(self):
        kofi = self.user("kofi", REGISTRANTS)
        with self.assertLogs("gcop.visits", "INFO") as noted:
            for _ in range(3):
                kofi.get("/dashboard/")
            kofi.get("/member-list/")
            kofi.get("/still-here")
            self.client.get("/", headers={"User-Agent": "GCOP-Launcher"})
            kofi.post(reverse("logout"))
            self.client.post("/", {"username": "kofi", "password": "wrong-pass"})
            self.client.post("/", {"username": "kofi", "password": "right-pass"})
            boss = self.user("chief", is_staff=True, is_superuser=True)
            boss.get(f"/print_preview/{self.member.pk}")
            boss.get("/users_search_view/Secretname/none/none")
            boss.get("/search_member/?f_name=Secretname&l_name=&phone_num=")
            boss.get("/member-list/?columns=surname&download=xlsx")
            boss.get("/admin/")
        notes = [re.sub(r" \[.*", "", r.getMessage()) for r in noted.records]
        self.assertEqual(notes, [
            *["kofi (kofi) opened Dashboard"] * 3, "kofi (kofi) opened Member list - NOT ALLOWED",
            "kofi (kofi) logged out", "Someone not logged in tried to log in - wrong name or password", "kofi (kofi) logged in",
            f"chief (chief) opened Member details, member {self.member.pk}", "chief (chief) opened Users search view",
            "chief (chief) opened Find member", "chief (chief) opened Member list, xlsx file", "chief (chief) opened Admin: Index"])

    def test_superusers_see_who_is_online(self):
        online._seen.clear()
        ann = self.user("ann", DETAILS)
        self.assertEqual(ann.get("/still-here").status_code, 204)
        self.user("away")  # never opened a page
        self.assertEqual(Client().get("/still-here").status_code, 302)  # not logged in
        self.boss.get("/dashboard/")
        self.assertContains(self.boss.get("/dashboard/"), "Online now: 2")
        self.assertEqual(online.people_online(), ["ann", "boss"])
        self.assertNotContains(ann.get("/dashboard/"), "Online now")
        ann.post(reverse("logout"))
        self.assertEqual(online.people_online(), ["boss"])
        with mock.patch.object(online.time, "monotonic", return_value=online.time.monotonic() + 151):
            self.assertEqual(online.people_online(), [])

    def test_member_list_filters_columns_and_files(self):
        other = Branches.objects.create(branch_name="Shalom Temple")
        kofi = Member.objects.create(
            f_name="Osei Ɔ😀", l_name="=1+1", phone_number="0244", gender="Male", church_branch=other,
            date_of_birth=timezone.localdate() - relativedelta(years=30), baptism_status=False)
        Member.objects.create(f_name="Nobranch", l_name="Esi", gender="female")
        ChurchPositions.objects.create(member=kofi, position_name="NONE")
        Joinedgroups.objects.create(member=kofi, group_id=5)

        def names(**query):
            page = self.boss.get("/member-list/", {"columns": "surname", **query})
            return [row[1] for row in page.context.get("rows", [])]

        everyone = ["Mensah", "Nobranch", "Osei Ɔ😀"]
        self.assertEqual(names(), everyone)
        self.assertEqual(names(branch=[self.branch.pk]), ["Mensah"])
        self.assertEqual(names(branch=[other.pk, "none"]), everyone[1:])
        self.assertEqual(names(group=[3, 5]), ["Mensah", "Osei Ɔ😀"])  # Mensah is in both, listed once
        self.assertEqual(names(gender="male"), ["Osei Ɔ😀"])
        self.assertEqual(names(age_from=30, age_to=30), ["Osei Ɔ😀"])
        self.assertEqual(names(age_from=31), [])
        self.assertEqual(names(baptised="no"), ["Osei Ɔ😀"])
        self.assertContains(self.boss.get("/member-list/"), "<th scope=\"col\">Other names</th>")
        self.assertContains(self.boss.get("/member-list/?sort=name"), "Tick at least one column")
        self.assertContains(self.boss.get("/member-list/?columns=surname&branch=999"), "Church branch")

        query = {"columns": list(member_list.COLUMNS), "branch": [other.pk], "group": [5]}
        reply = self.boss.get("/member-list/", {**query, "download": "xlsx"})
        today = f"{timezone.localdate():%Y-%m-%d}"
        self.assertIn(f'"GCOP-members_Shalom-Temple_Ushers_{today}.xlsx"', reply["Content-Disposition"])
        sheet = load_workbook(io.BytesIO(reply.content)).active
        row = dict(zip([c.value for c in sheet[5]], sheet[6]))
        self.assertEqual((row["Surname"].value, row["Phone number"].value), ("Osei Ɔ😀", "0244"))
        self.assertEqual((row["Other names"].value, row["Other names"].data_type), ("=1+1", "s"))
        self.assertIsNone(row["Position held"].value or None)
        self.assertEqual(row["Age"].value, 30)
        for columns in (["surname"], list(member_list.COLUMNS)):
            reply = self.boss.get("/member-list/", {"columns": columns, "download": "pdf"})
            self.assertTrue(reply.content.startswith(b"%PDF"))
            self.assertIn(f'"GCOP-members_All_{today}.pdf"', reply["Content-Disposition"])

    def test_lists_can_be_searched(self):
        kofi = Member.objects.create(f_name="Osei", l_name="Kofi Ɔba", phone_number="024-412 3456")
        for i in range(120):  # more than the preview shows
            Member.objects.create(f_name="Aaa", l_name=f"Person {i}")

        for address in ("/member-list/", "/attendance-list/"):
            def names(search, **query):
                page = self.boss.get(address, {"columns": "surname", "when": "all", "search": search, **query})
                return [row[1] for row in page.context.get("rows", [])]

            for search in ("osei", "KOFI os", " ɔba ", "0244123456", "024-412", f"gcop-{kofi.pk:06d}"):
                with self.subTest(address=address, search=search):
                    self.assertEqual(names(search), ["Osei"])
            self.assertEqual(names("osei ama"), [])
            self.assertEqual(names("mensah", gender="male"), [])  # together with the filters
            self.assertEqual(len(names("")), 100)
            reply = self.boss.get(address, {"columns": "surname", "when": "all", "search": "osei", "download": "xlsx"})
            sheet = load_workbook(io.BytesIO(reply.content)).active
            self.assertEqual([r[1].value for r in sheet.iter_rows(min_row=6)], ["Osei"])
            self.assertIn("Search: osei", sheet["A2"].value)
        summary = self.boss.get("/attendance-list/", {"columns": "surname", "when": "all", "search": "osei"}).context["summary"]
        Attendance.objects.create(member=self.member)
        self.assertEqual(self.boss.get("/attendance-list/", {
            "columns": "surname", "when": "all", "search": "osei"}).context["summary"]["came"], summary["came"] + 1)

    def test_every_table_has_a_search_box(self):
        Member.objects.create(f_name="Mensah", l_name="Yaw", member_image="photo")
        Attendance.objects.create(member=self.member)
        for address in ("/dashboard/", "/attendance-today/", "/members-without-images/", "/to-print/",
                        "/search_member/?f_name=mensah", "/member-list/", "/attendance-list/"):
            with self.subTest(address=address):
                page = self.boss.get(address)
                self.assertContains(page, "<table>", count=1)
                self.assertContains(page, 'type="search"', count=1)
        self.assertContains(self.boss.get("/members-without-images/"), 'data-search="GCOP-000001"')
        self.assertNotContains(self.boss.get("/search_member/?phone_num=0201"), 'type="search"')  # one result

    def test_dashboard_charts(self):
        def charts(client):
            return {c["title"]: {b["label"]: b["number"] for b in c["bars"]}
                    for c in client.get("/dashboard/").context["charts"]}

        today, now = timezone.localdate(), timezone.now()
        other = Branches.objects.create(branch_name="Shalom Temple")
        kofi = Member.objects.create(f_name="Osei", l_name="Kofi", gender="Male", church_branch=other,
                                     date_of_birth=today - relativedelta(years=30), created_at=now - timedelta(days=800))
        Joinedgroups.objects.create(member=kofi, group_id=5)
        for member, days in ((self.member, 0), (self.member, 0), (kofi, 0), (kofi, 7), (kofi, 200)):
            Attendance.objects.create(member=member, scanned_at=now - timedelta(days=days))
        found = charts(self.boss)
        self.assertEqual(list(found["Attendance by week"].values()), [0] * 6 + [1, 2])  # once per member each week
        self.assertEqual(list(found["New members by month"].values()), [0] * 11 + [1])
        self.assertEqual((found["Members by age"]["18–35"], found["Members by age"]["Unknown"]), (1, 1))
        self.assertEqual(found["Members by gender"], {"Female": 1, "Male": 1})
        self.assertEqual(found["Largest church groups"], {"Ushers": 2, "Church Choir": 1})
        self.assertEqual(found["Members by branch"], {"Mercy Temple": 1, "Shalom Temple": 1})

        page = self.boss.get("/dashboard/")
        self.assertEqual([c["kind"] for c in page.context["charts"]], ["line", "column", "column", "bar", "pie", "pie", "pie"])
        self.assertContains(page, "<svg", count=8)  # the charts and the theme button
        self.assertContains(page, 'class="slice"', count=6)
        self.assertContains(page, "Female: 1 (50%)")

        mine = charts(self.user("near", "Mercy Temple: Admin"))  # one branch only
        self.assertEqual(mine["Attendance by week"], dict(zip(found["Attendance by week"], [0] * 7 + [1])))
        self.assertEqual(mine["Members by gender"], {"Female": 1})
        self.assertEqual(mine["Largest church groups"], {"Church Choir": 1, "Ushers": 1})
        self.assertNotIn("Members by branch", mine)
        self.assertEqual(list(charts(self.user("looker", "Mercy Temple: Attendance list only"))), ["Attendance by week"])
        self.assertEqual(charts(self.user("photo", PHOTOS)), {})

    def test_admin_and_error_pages_look_like_the_app(self):
        boss = self.user("chief", is_staff=True, is_superuser=True)
        page = boss.get("/admin/")
        self.assertContains(page, "GCOP Admin")
        self.assertContains(page, "Church branches")
        self.assertNotContains(page, "Branchess")
        page = boss.get("/admin/GCOP_/member/?o=2")  # sorted by surname
        self.assertContains(page, "Other names")
        self.assertNotContains(page, "F name")
        self.assertContains(boss.get(f"/admin/GCOP_/member/{self.member.pk}/change/"), "Next of kin")
        self.assertContains(boss.get(f"/admin/GCOP_/branches/{self.branch.pk}/change/"), "<h2>Mercy Temple</h2>", html=True)
        with mock.patch("GCOP_.views.own_branch", side_effect=RuntimeError), self.assertLogs("django.request", "ERROR"):
            self.assertContains(boss.get("/to-print/"), "This page could not be shown", status_code=500)

    def test_admin_tables_can_be_searched(self):
        ChurchPositions.objects.create(member=self.member, position_name="Usher")
        Relations.objects.create(f_name="Mensah", l_name="Esi", relationship="child")
        boss = self.user("chief", is_staff=True, is_superuser=True)
        for table, search in (("member", "mensah"), ("member", str(self.member.pk)), ("branches", "mercy"),
                              ("groups", "choir"), ("joinedgroups", "choir"), ("churchpositions", "usher"),
                              ("relations", "esi")):
            with self.subTest(table=table, search=search):
                page = boss.get(f"/admin/GCOP_/{table}/", {"q": search})
                self.assertEqual(page.context["cl"].result_count, 1)
                self.assertEqual(boss.get(f"/admin/GCOP_/{table}/", {"q": "zzz"}).context["cl"].result_count, 0)

    def test_registration_checklist(self):
        self.assertContains(self.boss.get("/user_form"), 'href="/registration-checklist/"')
        reply = self.boss.get("/registration-checklist/")
        self.assertTrue(reply.content.startswith(b"%PDF"))
        self.assertIn("GCOP-registration-checklist.pdf", reply["Content-Disposition"])

    def test_attendance_list(self):
        today = timezone.localdate()
        noon = timezone.now().replace(hour=12, minute=0, second=0, microsecond=0)
        ago = lambda days, hour=9: noon.replace(hour=hour) - timedelta(days=days)
        other = Branches.objects.create(branch_name="Shalom Temple")

        def person(name, days=(), branch=self.branch, registered=400, hour=9):
            m = Member.objects.create(f_name=name, l_name="X", church_branch=branch, created_at=ago(registered))
            for d in days:
                Attendance.objects.create(member=m, scanned_at=ago(d, hour))
            return m

        person("Always", (0, 7, 14, 70))
        person("Gone", (70,), hour=15)
        person("New", registered=8)  # two services since then
        person("Elsewhere", (), other)  # that branch had no services
        person("Nobranch", (), None)

        def rows(**query):
            page = self.boss.get("/attendance-list/", {"when": "all", "columns": ["surname"], **query})
            return [r[1:] for r in page.context.get("rows", [])], page

        def names(**query):
            return [r[0] for r in rows(**query)[0]]

        self.assertEqual(names(), ["Always", "Elsewhere", "Gone", "Mensah", "New", "Nobranch"])
        week = {"when": "week", "day": today}
        self.assertEqual(names(**week, who="came"), ["Always"])
        self.assertEqual(names(**week, who="missed"), ["Gone", "Mensah", "New", "Nobranch"])
        self.assertEqual(names(who="never"), ["Elsewhere", "Mensah", "New", "Nobranch"])
        self.assertEqual(names(away="28"), ["Gone"])
        self.assertEqual(names(often="every"), ["Always"])
        self.assertEqual(names(often="rarely"), ["Gone"])
        self.assertEqual(names(time_from="14:00"), ["Gone"])
        self.assertEqual(names(time_to="09:00"), ["Always"])
        self.assertEqual(names(least="2", who="missed"), ["Nobranch"])  # only the day with two people
        self.assertEqual(rows(least="2")[1].context["summary"]["services"], 1)
        reply = self.boss.get("/attendance-list/", {"when": "all", "away": "28", "columns": "surname", "download": "pdf"})
        self.assertIn(f"All-time_Away-4-weeks-or-more_{today}.pdf", reply["Content-Disposition"])
        self.assertEqual(names(when="dates", start=today - timedelta(days=70), end=today - timedelta(days=70),
                               who="came"), ["Always", "Gone"])
        columns = ["surname", "times", "missed", "held", "rate", "last", "away", "row"]
        found = {r[0]: r[1:] for r in rows(columns=columns)[0]}
        self.assertEqual(found["Gone"][:4] + found["Gone"][5:], ["1", "3", "4", "25", "2 months", "3"])
        self.assertEqual(found["New"], ["0", "2", "2", "0", "Never", "Never came", "2"])
        self.assertEqual(found["Elsewhere"][:4], ["0", "0", "0", ""])
        self.assertContains(rows(who="missed", time_from="10:00")[1], "have no check-in time")
        page = self.boss.get("/attendance-list/")
        for _, query in page.context["shortcuts"]:
            self.assertFalse(self.boss.get(f"/attendance-list/?{query}").context["form"].errors)
        everything = {"when": "all", "columns": list(attendance_list.COLUMNS)}
        for kind, start in (("pdf", b"%PDF"), ("xlsx", b"PK")):
            reply = self.boss.get("/attendance-list/", {**everything, "download": kind})
            self.assertTrue(reply.content.startswith(start))
            self.assertIn(f"GCOP-attendance_All-time_{today}.{kind}", reply["Content-Disposition"])

    def test_one_persons_attendance(self):
        noon = timezone.make_aware(timezone.datetime(2025, 3, 2, 12))  # a Sunday
        kofi, ama = (Member.objects.create(f_name=n, l_name="X", church_branch=self.branch,
                                           created_at=noon - timedelta(days=900)) for n in ("Kofi", "Amaa"))
        late = Member.objects.create(f_name="Late", l_name="X", church_branch=self.branch, is_deceased=True,
                                     date_of_death="2025-03-05", created_at=noon - timedelta(days=900))
        weeks = lambda n, **t: noon.replace(**t) + timedelta(weeks=n)
        for n in (-52, 0, 1, 2, 9):
            Attendance.objects.create(member=ama, scanned_at=weeks(n))
        for n in (-52, 0, 2):
            Attendance.objects.create(member=kofi, scanned_at=weeks(n, hour=9, minute=5))
        url = f"/attendance-list/{kofi.pk}/"

        page = self.boss.get(url)
        numbers = lambda y: (y["year"], y["came"], y["held"], y["rate"])
        self.assertEqual([numbers(y) for y in page.context["years"]], [(2025, 2, 4, 50), (2024, 1, 1, 100)])
        self.assertEqual((page.context["total"]["came"], page.context["total"]["held"]), (3, 5))
        self.assertEqual([(m["name"].month, m["came"], m["held"]) for m in page.context["months"]], [(5, 0, 1), (3, 2, 3)])
        for text in ("24 Feb – 2 Mar", "Sunday, 2 Mar", "9:05 AM", "✗ Missed", "✓ Came"):
            self.assertContains(page, text)
        page = self.boss.get(url + "?year=2024")
        self.assertEqual(page.context["chosen"]["year"], 2024)
        self.assertNotContains(page, "✗ Missed")
        for odd in ("?year=1900", "?year=x&least=-1", "?year=²", "?least=0"):
            self.assertEqual(self.boss.get(url + odd).context["chosen"]["year"], 2025)
        self.assertEqual(self.boss.get(url + "?least=2").context["chosen"]["held"], 2)  # as on the list
        self.assertEqual(self.boss.get(f"/attendance-list/{late.pk}/").context["total"]["held"], 2)  # not after death
        nobody = Member.objects.create(f_name="New", l_name="X", church_branch=self.branch)
        self.assertContains(self.boss.get(f"/attendance-list/{nobody.pk}/"), "No attendance yet")

        # The list leads there and back, and the numbers agree
        query = "when=year&year=2025&columns=surname&columns=times&columns=missed&search=kofi"
        page = self.boss.get(f"/attendance-list/?{query}")
        self.assertEqual(page.context["rows"], [["1", "Kofi", "2", "2"]])
        link = re.search(rf'href="({url}[^"]*)"', page.content.decode())[1].replace("&amp;", "&")
        page = self.boss.get(link)
        self.assertEqual((page.context["chosen"]["came"], page.context["chosen"]["missed"]), (2, 2))
        self.assertEqual(page.context["back"], f"/attendance-list/?{query}")
        self.assertContains(self.boss.get(f"/print_preview/{kofi.pk}"), f'href="{url}"')

        # Only for people of the viewer's own branch
        far = Member.objects.create(f_name="Far", l_name="X", church_branch=Branches.objects.create(branch_name="USA"))
        viewer = self.user("view", "Mercy Temple: Attendance list only")
        self.assertEqual(viewer.get(url).status_code, 200)
        self.assertNotContains(viewer.get(url), "Member details")
        self.assertEqual(viewer.get(f"/attendance-list/{far.pk}/").status_code, 404)

    def test_pdfs_accept_ghanaian_letters_and_emoji(self):
        Member.objects.filter(pk=self.member.pk).update(
            f_name="Kɔfi Ŋmɛ", l_name="Ɛsi 😀 " + "Long " * 18, history="Ɔkɔɔ sukuu “yie” 😀"
        )
        Attendance.objects.create(member=self.member)
        for url in (f"/download-pdf/{self.member.pk}/", "/print-attendance/"):
            reply = self.boss.get(url)
            self.assertEqual(reply.status_code, 200)
            self.assertTrue(reply.content.startswith(b"%PDF"))

    def test_photo_links_are_https(self):
        with mock.patch.object(cloudinary.config(), "cloud_name", "demo"):
            self.member.member_image = "image/upload/v1/x.png"
            self.member.save()
            self.member.refresh_from_db()
            self.assertTrue(self.member.member_image.url.startswith("https://"))

    def test_only_landscape_or_square_photos_are_uploaded(self):
        def photo(width, height, turn=1, kind="JPEG"):
            exif, file = Image.Exif(), io.BytesIO()
            exif[0x0112] = turn
            Image.new("RGB", (width, height)).save(file, kind, exif=exif)
            return file.getvalue()

        cases = [
            (photo(60, 40), None), (photo(50, 50), None), (photo(60, 40, kind="PNG"), None),
            (photo(40, 60, turn=6), None),  # shown as landscape
            (photo(40, 60), "portrait"), (photo(60, 40, turn=6), "portrait"),
            (b"not a photo", "be read as a photo"),
        ]
        url = f"/upload-member-image/{self.member.pk}/"
        saved = cloudinary.CloudinaryResource("x", version="1", format="jpg", type="upload", resource_type="image")
        for content, problem in cases:
            with self.subTest(problem=problem, size=len(content)), mock.patch(
                "cloudinary.uploader.upload_resource", return_value=saved
            ) as upload:
                reply = self.boss.post(url, {"member_image": SimpleUploadedFile("p.jpg", content)})
                self.assertEqual(upload.called, problem is None)
                if problem:
                    self.assertContains(reply, problem)
                else:
                    self.assertEqual(reply.status_code, 302)

    def test_admin_has_the_same_photo_check(self):
        admin = self.user("admin", is_staff=True, is_superuser=True)
        file = io.BytesIO()
        Image.new("RGB", (40, 60)).save(file, "JPEG")
        url = f"/admin/GCOP_/member/{self.member.pk}/change/"
        self.assertContains(admin.get(url), "tithe_card_num")  # every field is still there
        with mock.patch("cloudinary.uploader.upload_resource") as upload:
            reply = admin.post(url, {"member_image": SimpleUploadedFile("p.jpg", file.getvalue())})
        self.assertContains(reply, "This photo is portrait")
        self.assertFalse(upload.called)

    def test_card_checks_the_photo_shape(self):
        url = f"/card_details/{self.member.pk}"
        self.assertNotContains(self.boss.get(url), "photoWarning")
        Member.objects.filter(pk=self.member.pk).update(member_image="image/upload/v1/x.jpg")
        with mock.patch.object(cloudinary.config(), "cloud_name", "demo"):
            page = self.boss.get(url)
        self.assertContains(page, "naturalWidth < photo.naturalHeight")
        self.assertContains(page, f"/upload-member-image/{self.member.pk}/")

    def test_scanner_and_card_need_no_other_website(self):
        for url in ("/save_qr/", f"/card_details/{self.member.pk}"):
            self.assertNotRegex(self.boss.get(url).content.decode(), r'src="https?://')
