"""Main checks for the app. Run: python manage.py test

They use an empty test database on this computer, never your real data.
"""
import json
import re
import threading
from unittest import mock

import cloudinary
from django.contrib.auth.models import Group, User
from django.db import connection
from django.test import Client, TestCase, TransactionTestCase, override_settings
from django.urls import reverse

from . import access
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
        }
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

    def test_scanner_and_card_need_no_other_website(self):
        for url in ("/save_qr/", f"/card_details/{self.member.pk}"):
            self.assertNotRegex(self.boss.get(url).content.decode(), r'src="https?://')
