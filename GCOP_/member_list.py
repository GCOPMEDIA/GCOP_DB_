"""The member list page: filters, columns, and the PDF and Excel files."""
import re
from datetime import date
from io import BytesIO

from dateutil.relativedelta import relativedelta
from django import forms
from django.db.models import F, Q
from django.utils import timezone
from openpyxl import Workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from .models import Branches, ChurchPositions, Groups, Joinedgroups, Member
from .pdf import ChurchPDF, printable

NO_POSITION = {"", "none", "no", "nil", "n/a", "no position"}  # typed by people without one
NO_BRANCH = "none"


def age(born):
    return relativedelta(timezone.localdate(), born).years if born else None


def tidy(text):
    return " ".join(str(text or "").split())


def registered_on(m):
    return timezone.localtime(m.created_at).date() if m.created_at else None


def yes_no(value):
    return "" if value is None else "Yes" if value else "No"


# key: (heading, value). Shown in this order on the page and in the files.
COLUMNS = {
    "id": ("Member ID", lambda m: m.card_number),
    "surname": ("Surname", lambda m: tidy(m.f_name)),
    "names": ("Other names", lambda m: tidy(m.l_name)),
    "gender": ("Gender", lambda m: tidy(m.gender).capitalize()),
    "age": ("Age", lambda m: age(m.date_of_birth)),
    "born": ("Date of birth", lambda m: m.date_of_birth),
    "phone": ("Phone number", lambda m: tidy(m.phone_number)),
    "emergency": ("Emergency contact", lambda m: tidy(m.emergency_num)),
    "marital": ("Marital status", lambda m: tidy(m.marital_status).capitalize()),
    "branch": ("Church branch", lambda m: tidy(m.church_branch.branch_name) if m.church_branch else ""),
    "groups": ("Church groups", lambda m: ", ".join(m.group_names)),
    "position": ("Position held", lambda m: ", ".join(m.position_names)),
    "occupation": ("Occupation", lambda m: tidy(m.occupation)),
    "hometown": ("Hometown", lambda m: tidy(m.hometown)),
    "lives": ("Lives in", lambda m: tidy(m.place_of_residence)),
    "address": ("Address", lambda m: tidy(m.address)),
    "joined": ("Joined church", lambda m: m.date_joined),
    "baptised": ("Baptised", lambda m: yes_no(m.baptism_status)),
    "baptised_here": ("Baptised at GCOP", lambda m: yes_no(m.baptist_at_gcop)),
    "kin": ("Next of kin", lambda m: tidy(m.nxt_of_kin)),
    "welfare": ("Welfare card no.", lambda m: tidy(m.welfare_card_num)),
    "tithe": ("Tithe card no.", lambda m: tidy(m.tithe_card_num)),
    "registered": ("Registered on", registered_on),
}
USUAL_COLUMNS = ["surname", "names", "gender", "phone", "branch", "groups"]
SORTS = {
    "name": ("Surname", ["f_name", "l_name"]),
    "branch": ("Church branch, then surname", ["church_branch__branch_name", "f_name", "l_name"]),
    "oldest": ("Oldest first", ["date_of_birth", "f_name"]),
    "youngest": ("Youngest first", ["-date_of_birth", "f_name"]),
    "newest": ("Newest registration first", ["-member_id"]),
}


# The list of members who have died
DIED = {
    "died": ("Date of death", lambda m: m.date_of_death),
    "died_age": ("Age at death", lambda m: relativedelta(m.date_of_death, m.date_of_birth).years
                 if m.date_of_death and m.date_of_birth else None),
}
_first = ("id", "surname", "names", "gender")
DECEASED_COLUMNS = {**{k: COLUMNS[k] for k in _first}, **DIED,
                    **{k: v for k, v in COLUMNS.items() if k not in (*_first, "age")}}
DECEASED_USUAL_COLUMNS = ["surname", "names", "gender", "died", "died_age", "branch", "groups"]
DECEASED_SORTS = {
    "died": ("Latest death first", [F("date_of_death").desc(nulls_last=True), "f_name", "l_name"]),
    **{k: SORTS[k] for k in ("name", "branch")},
}


class MemberListForm(forms.Form):
    deceased, sorts = False, SORTS  # living members only: see DeceasedListForm
    ticks = forms.CheckboxSelectMultiple
    branch = forms.MultipleChoiceField(label="Church branch", required=False, widget=ticks)
    group = forms.MultipleChoiceField(label="Church groups", required=False, widget=ticks)
    gender = forms.ChoiceField(required=False, choices=[("", "Everyone"), ("male", "Male"), ("female", "Female")])
    marital = forms.ChoiceField(label="Marital status", required=False, choices=[
        ("", "Any"), ("single", "Single"), ("married", "Married"), ("divorced", "Divorced"), ("widowed", "Widowed")])
    baptised = forms.ChoiceField(required=False, choices=[("", "Any"), ("yes", "Baptised"), ("no", "Not baptised")])
    age_from = forms.IntegerField(label="Age from", required=False, min_value=0, max_value=130)
    age_to = forms.IntegerField(label="Age to", required=False, min_value=0, max_value=130)
    sort = forms.ChoiceField(label="Sort by", required=False, choices=[(k, v[0]) for k, v in SORTS.items()])
    search = forms.CharField(label="Search the list", required=False, max_length=100, widget=forms.TextInput(attrs={
        "type": "search", "form": "list-form", "placeholder": "Name, phone number or member ID",
        "autocomplete": "off", "spellcheck": "false"}))
    columns = forms.MultipleChoiceField(
        label="Columns to show", widget=ticks, choices=[(k, v[0]) for k, v in COLUMNS.items()],
        error_messages={"required": "Tick at least one column."})

    def __init__(self, *args, branches=None, **kwargs):
        """branches: the only ones this person may see, or None for all."""
        super().__init__(*args, **kwargs)
        self.branches = branches
        self.fields["branch"].choices = [
            (str(b.pk), tidy(b.branch_name)) for b in Branches.objects.order_by("branch_name")
            if branches is None or b.pk in branches
        ] + ([(NO_BRANCH, "No branch recorded")] if branches is None else [])
        self.fields["group"].choices = [
            (str(g.pk), tidy(g.group_name)) for g in Groups.objects.order_by("group_name")]

    def clean(self):
        data = super().clean()
        start, end = data.get("age_from"), data.get("age_to")
        if start is not None and end is not None and start > end:
            self.add_error("age_to", "This must not be lower than “Age from”.")
        return data

    def chosen(self, name):
        """What people see for the ticked or picked values."""
        value = self.cleaned_data[name]
        labels = dict(self.fields[name].choices)
        return [labels[v] for v in (value if isinstance(value, list) else [value] if value else [])]

    def filters(self):
        """[(heading, choices)] for the filters in use."""
        found = [(self.fields[n].label or n.capitalize(), self.chosen(n))
                 for n in ("branch", "group", "gender", "marital", "baptised")]
        if self.branches is not None and not self.cleaned_data["branch"]:
            found[0] = (found[0][0], [name for _, name in self.fields["branch"].choices])
        start, end = self.cleaned_data.get("age_from"), self.cleaned_data.get("age_to")
        if start is not None and end is not None:
            found.append(("Age", [f"{start} to {end}"]))
        elif start is not None:
            found.append(("Age", [f"{start} and over"]))
        elif end is not None:
            found.append(("Age", [f"{end} and under"]))
        if self.cleaned_data["search"]:
            found.append(("Search", [self.cleaned_data["search"]]))
        return [(heading, values) for heading, values in found if values]


class DeceasedListForm(MemberListForm):
    """The same filters, for members who have died."""
    deceased, sorts = True, DECEASED_SORTS

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["sort"].choices = [(k, v[0]) for k, v in self.sorts.items()]
        self.fields["columns"].choices = [(k, v[0]) for k, v in DECEASED_COLUMNS.items()]
        del self.fields["age_from"], self.fields["age_to"]  # these are about today's age


def find_members(form):
    """Living members, or the deceased ones for a DeceasedListForm."""
    data = form.cleaned_data
    members = Member.objects.select_related("church_branch").filter(is_deceased=form.deceased)
    if form.branches is not None:
        members = members.filter(church_branch__in=form.branches)
    if data["branch"]:
        query = Q(church_branch__in=[b for b in data["branch"] if b != NO_BRANCH])
        if NO_BRANCH in data["branch"]:
            query |= Q(church_branch__isnull=True)
        members = members.filter(query)
    if data["group"]:  # in any of the groups; a subquery, so nobody is listed twice
        members = members.filter(
            pk__in=Joinedgroups.objects.filter(group__in=data["group"], member__isnull=False).values("member"))
    if data["gender"]:
        members = members.filter(gender__iexact=data["gender"])
    if data["marital"]:
        members = members.filter(marital_status__iexact=data["marital"])
    if data["baptised"]:
        members = members.filter(baptism_status=data["baptised"] == "yes")
    today = timezone.localdate()
    if data.get("age_from") is not None:
        members = members.filter(date_of_birth__lte=today - relativedelta(years=data["age_from"]))
    if data.get("age_to") is not None:
        members = members.filter(date_of_birth__gt=today - relativedelta(years=data["age_to"] + 1))
    members = list(members.order_by(*form.sorts.get(data["sort"], SORTS["name"])[1], "member_id"))

    groups, positions = {}, {}
    for member, name in Joinedgroups.objects.filter(group__isnull=False).order_by(
            "group__group_name").values_list("member", "group__group_name"):
        groups.setdefault(member, []).append(tidy(name))
    for member, name in ChurchPositions.objects.order_by("pk").values_list("member", "position_name"):
        if tidy(name).lower() not in NO_POSITION:
            positions.setdefault(member, []).append(tidy(name))
    for member in members:
        member.group_names = groups.get(member.pk, [])
        member.position_names = positions.get(member.pk, [])
    return members


def matches(m, search):
    """Every word typed is somewhere in the member's name, phone number or member ID."""
    phone = tidy(m.phone_number)
    text = " ".join([tidy(m.f_name), tidy(m.l_name), m.card_number, phone, re.sub(r"\D", "", phone)]).casefold()
    return all(word in text for word in search.casefold().split())


def table(form, members, all_columns=COLUMNS):
    """(headings, rows) with a running number first."""
    columns = [all_columns[c] for c in all_columns if c in form.cleaned_data["columns"]]
    members = [m for m in members if matches(m, form.cleaned_data["search"])]
    rows = [[number] + [value(m) for _, value in columns] for number, m in enumerate(members, 1)]
    return ["No."] + [heading for heading, _ in columns], rows


def shown(value):
    if isinstance(value, date):
        return f"{value.day} {value:%b %Y}"
    return "" if value is None else str(value)


def describe(filters, about="member"):
    return " · ".join(f"{heading}: {', '.join(values)}" for heading, values in filters) or (
        "All deceased members" if about == "deceased" else "All members")


def file_name(filters, kind, about="member"):
    """GCOP-members_Mercy-Temple_Ushers_2026-12-30.pdf"""
    parts = []
    for heading, values in filters:
        text = "-".join(values) if len(values) <= 2 else f"{len(values)}-{'branches' if 'branch' in heading else 'groups'}"
        text = {"Age": "Age-", "Not seen for": "Away-"}.get(heading, "") + text
        parts.append(re.sub(r"[^A-Za-z0-9]+", "-", re.sub(r"['’]", "", text)).strip("-"))
    middle = "_".join(p for p in parts if p)[:100].strip("-_") or "All"
    return f"GCOP-{'members' if about == 'member' else about}_{middle}_{timezone.localdate():%Y-%m-%d}.{kind}"


# ---- Excel
def excel(headings, rows, filters, about="member"):
    book = Workbook()
    sheet = book.active
    sheet.title = "Members"
    today = timezone.localdate()
    sheet["A1"], sheet["A1"].font = f"GCOP {about} list", Font(bold=True, size=14)
    put(sheet["A2"], describe(filters, about))
    put(sheet["A3"], f"{len(rows)} member{'' if len(rows) == 1 else 's'}, {shown(today)}")
    for column, heading in enumerate(headings, 1):
        cell = sheet.cell(5, column, heading)
        cell.font, cell.fill = Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor="663399")
        cell.alignment = Alignment(vertical="center", wrap_text=True)
    for number, row in enumerate(rows, 6):
        for column, value in enumerate(row, 1):
            put(sheet.cell(number, column), value)
    for column, heading in enumerate(headings, 1):
        longest = max([len(heading)] + [len(shown(r[column - 1])) for r in rows])
        sheet.column_dimensions[get_column_letter(column)].width = min(longest, 45) + 3
    last = f"{get_column_letter(len(headings))}{5 + len(rows)}"
    sheet.freeze_panes = "A6"
    sheet.auto_filter.ref = f"A5:{last}"
    sheet.print_title_rows = "5:5"
    sheet.page_setup.orientation, sheet.page_setup.paperSize = "landscape", sheet.PAPERSIZE_A4
    sheet.sheet_properties.pageSetUpPr.fitToPage = True
    sheet.page_setup.fitToHeight = 0
    file = BytesIO()
    book.save(file)
    return file.getvalue()


def put(cell, value):
    if isinstance(value, str):
        cell.value = ILLEGAL_CHARACTERS_RE.sub("", value)
        cell.data_type = "s"  # so text starting with = is never run as a formula
        cell.alignment = Alignment(vertical="top", wrap_text=cell.row > 5)
    else:
        cell.value = value
        cell.alignment = Alignment(vertical="top", horizontal="left")
        if isinstance(value, date):
            cell.number_format = "d mmm yyyy"


# ---- PDF
class ListPDF(ChurchPDF):
    about = "member"

    def footer(self):
        self.set_y(-12)
        self.set_font("DejaVu", "", 8)
        self.cell(0, 6, f"GCOP {self.about} list, {shown(timezone.localdate())}. Page {self.page_no()} of {{nb}}", align="C")

    def wrap(self, text, width):
        """Lines that fit the width, breaking a word only if it is too long by itself."""
        lines, line = [], ""
        for word in printable(text).split():
            both = f"{line} {word}" if line else word
            if self.get_string_width(both) <= width:
                line = both
                continue
            if line:
                lines.append(line)
            while len(word) > 1 and self.get_string_width(word) > width:
                cut = len(word) - 1
                while cut > 1 and self.get_string_width(word[:cut]) > width:
                    cut -= 1
                lines.append(word[:cut])
                word = word[cut:]
            line = word
        return lines + [line] if line or not lines else lines


GAP = 2.5  # space beside the text in a cell
# Paper to try, from the easiest to read and print: (direction, size, usable width, text size)
PAPERS = [("P", "A4", 190, 9), ("L", "A4", 277, 9), ("L", "A4", 277, 8), ("L", "A4", 277, 7),
          ("L", "A3", 400, 8), ("L", "A3", 400, 7), ("L", "A3", 400, 6)]


def column_widths(pdf, headings, rows, size):
    """(narrowest, comfortable) width of each column at this text size."""
    found = []
    for column, heading in enumerate(headings):
        texts = {printable(r[column]) for r in rows}
        pdf.set_font("DejaVu", "B", size)
        least = max(pdf.get_string_width(w) for w in heading.split())
        full = pdf.get_string_width(heading)
        pdf.set_font("DejaVu", "", size)
        for text in texts:
            full = max(full, pdf.get_string_width(text))
            least = max([least] + [min(pdf.get_string_width(w), 35) for w in text.split()])
        found.append((least + GAP, max(least, min(full, 65)) + GAP))
    return found


def pdf(headings, rows, filters, about="member"):
    rows = [[shown(v) for v in row] for row in rows]
    ruler = ListPDF()
    for direction, paper, room, size in PAPERS:
        widths = column_widths(ruler, headings, rows, size)
        least, full = sum(w[0] for w in widths), sum(w[1] for w in widths)
        if full <= room or (direction == "L" and least <= room * 0.9):
            break
    if full <= room:
        widths = [w[1] * room / full for w in widths]
    elif least <= room:
        widths = [a + (b - a) * (room - least) / (full - least) for a, b in widths]
    else:
        widths = [w[0] * room / least for w in widths]

    page = ListPDF(direction, "mm", paper)
    page.about = about
    page.set_auto_page_break(False)
    page.alias_nb_pages()
    page.set_draw_color(200, 190, 212)
    height = size * 0.5

    def write(cells, bold=False, shade=None):
        page.set_font("DejaVu", "B" if bold else "", size)
        lines = [page.wrap(c, w - GAP + 0.01) for c, w in zip(cells, widths)]
        tall = max(len(x) for x in lines) * height + 2
        if not bold and page.get_y() + tall > page.h - 15:
            page.add_page()
            write(headings, bold=True)
            page.set_font("DejaVu", "", size)
        page.set_fill_color(*((102, 51, 153) if bold else shade or (255, 255, 255)))
        page.set_text_color(*((255, 255, 255) if bold else (33, 26, 43)))
        x, y = page.l_margin, page.get_y()
        for text, width in zip(lines, widths):
            page.rect(x, y, width, tall, "DF")
            for number, line in enumerate(text):
                page.set_xy(x + GAP / 2 - page.c_margin, y + 1 + number * height)
                page.cell(width, height, line)
            x += width
        page.set_text_color(33, 26, 43)
        page.set_xy(page.l_margin, y + tall)

    page.add_page()
    page.set_font("DejaVu", "B", 15)
    page.cell(0, 8, f"GCOP {about} list", ln=True)
    page.set_font("DejaVu", "", 9)
    page.multi_cell(0, 5, describe(filters, about))
    page.cell(0, 5, f"{len(rows)} member{'' if len(rows) == 1 else 's'}, {shown(timezone.localdate())}", ln=True)
    page.ln(3)
    write(headings, bold=True)
    for number, row in enumerate(rows):
        write(row, shade=(247, 243, 252) if number % 2 else None)
    return page.output(dest="S").encode("latin-1")
