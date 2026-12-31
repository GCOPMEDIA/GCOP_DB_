from django.urls import path
from .views import *
from django.urls import path

# Import the new view


urlpatterns = [
    path("", login_, name="login_"),
    path("still-here", still_here, name="still_here"),
    path("user_form", user_form_view, name="user_form"),
    path("registration-checklist/", registration_checklist, name="registration_checklist"),
    path(
        "registration-complete/<int:member_id>/",
        registration_complete,
        name="registration_complete",
    ),
    path(
        "members-without-images/", members_without_images, name="members_without_images"
    ),
    path(
        "upload-member-image/<int:member_id>/",
        upload_member_image,
        name="upload_member_image",
    ),
    path("print_preview/<member_id>", print_view, name="print_preview"),
    path("search_member/", member_form_view, name="member_form_view"),
    path(
        "users_search_view/<f_name>/<l_name>/<phone_num>",
        users_search_view,
        name="users_search_view",
    ),
    path("download-pdf/<int:member_id>/", download_pdf, name="download_pdf"),
    path("to-print/", to_print, name="to_print"),
    path("member-list/", member_list, name="member_list"),
    path("deceased-members/", deceased_members, name="deceased_members"),
    path("attendance-list/", attendance_list, name="attendance_list"),
    path("attendance-list/<int:member_id>/", member_attendance, name="member_attendance"),
    path("save_qr/", qr_code, name="qr_code"),
    path("card_details/<member_id>", card_details, name="card_details"),
    path("check-id", check_id, name="check_id"),
    path("attendance-today/", attendance, name="attendance"),
    path(
        "attendance-today-mercy-temple/",
        attendance_mercy_temple,
        name="attendance-mercy-temple",
    ),
    path(
        "dashboard/", dashboard, name="dashboard"
    ),  # New URL pattern for the dashboard view
    path("members/<int:member_id>/edit/", edit_details, name="edit_member"),
    path("print-attendance/", print_attendance, name="print_attendance"),
]
