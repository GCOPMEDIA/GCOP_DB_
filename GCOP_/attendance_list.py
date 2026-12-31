"""The attendance list page: who came, who did not, how often, and how to reach them.

A day counts as a service for a branch when its members checked in that day, so
nobody is marked absent for another branch's service, or for days before they
were registered.
"""
from collections import Counter, defaultdict
from datetime import date, timedelta
from statistics import median

from dateutil.relativedelta import relativedelta
from django import forms
from django.utils import timezone
from django.utils.http import urlencode

from . import member_list as lists
from .models import Attendance

OFTEN = {  # key: (label, from this %)
    "every": ("Every time", 100), "most": ("Most times", 75), "sometimes": ("Sometimes", 40),
    "rarely": ("Rarely", 1), "none": ("Not at all", 0),
}
WHO = {"": "Everyone", "came": "Came", "missed": "Did not come", "some": "Missed at least one service",
       "never": "Never checked in at all"}
AWAY = {"": "Any length", "14": "2 weeks or more", "28": "4 weeks or more", "90": "3 months or more",
        "180": "6 months or more", "365": "1 year or more"}
DAYS = ["Mondays", "Tuesdays", "Wednesdays", "Thursdays", "Fridays", "Saturdays", "Sundays"]


def clock(moment):
    return f"{moment:%I:%M %p}".lstrip("0")


def how_long(start, end):
    """'5 days', '3 weeks', '4 months' or '1 year 2 months'."""
    def count(number, word):
        return f"{number} {word}{'' if number == 1 else 's'}"

    days = (end - start).days
    if days < 1:
        return "Here today"
    if days < 14:
        return count(days, "day")
    if days < 60:
        return count(days // 7, "week")
    gap = relativedelta(end, start)
    if not gap.years:
        return count(gap.months, "month")
    return count(gap.years, "year") + (f" {count(gap.months, 'month')}" if gap.months else "")


def check_ins(m):
    """The newest few, such as '28 Dec 2026 at 9:05 AM'."""
    newest = [f"{lists.shown(t.date())} at {clock(t)}" for t in reversed(m.visits[-4:])]
    more = len(m.visits) - len(newest)
    return ", ".join(newest) + (f", and {more} more" if more else "")


def usual_time(m):
    if not m.visits:
        return ""
    minutes = int(median(t.hour * 60 + t.minute for t in m.visits))
    return clock(m.visits[0].replace(hour=minutes // 60, minute=minutes % 60))


COLUMNS = {
    "came": ("Came", lambda m: "Yes" if m.visits else "No" if m.held else "No service"),
    "times": ("Times came", lambda m: len(m.visits)),
    "missed": ("Times missed", lambda m: m.held - len(m.visits)),
    "held": ("Services held", lambda m: m.held),
    "rate": ("Attendance %", lambda m: m.rate),
    "often": ("How often", lambda m: OFTEN[m.often][0] if m.often else "No services"),
    "last": ("Last seen", lambda m: m.last_seen or "Never"),
    "away": ("Away for", lambda m: how_long(m.last_seen, timezone.localdate()) if m.last_seen else "Never came"),
    "row": ("Missed in a row", lambda m: m.missed_in_a_row),
    "checkins": ("Check-in times", check_ins),
    "usual": ("Usual arrival", usual_time),
    "years": ("Years attended", lambda m: ", ".join(map(str, m.years))),
}
names = ("id", "surname", "names", "phone", "emergency", "kin")
COLUMNS = {**{k: lists.COLUMNS[k] for k in names}, **COLUMNS,
           **{k: v for k, v in lists.COLUMNS.items() if k not in names}}
USUAL_COLUMNS = ["surname", "names", "phone", "came", "times", "missed", "last", "away"]
CONTACT_COLUMNS = ["surname", "names", "phone", "emergency", "kin", "branch", "last", "away", "row"]
SORTS = {
    "name": ("Surname", None),
    "away": ("Away longest first", lambda m: (m.last_seen is None, m.last_seen or date.max)),
    "missed": ("Missed most first", lambda m: len(m.visits) - m.held),
    "came": ("Came most first", lambda m: -len(m.visits)),
    "arrival": ("Earliest check-in first", lambda m: (not m.visits, m.visits and m.visits[0].time())),
}


class AttendanceListForm(lists.MemberListForm):
    when = forms.ChoiceField(label="Dates", required=False, choices=[
        ("week", "One week"), ("month", "One month"), ("year", "One year"), ("dates", "Between two dates"),
        ("all", "All time")])
    day = forms.DateField(label="Any day in that week or month", required=False)
    year = forms.ChoiceField(required=False)
    start = forms.DateField(label="From", required=False)
    end = forms.DateField(label="To", required=False)
    who = forms.ChoiceField(label="Who to list", required=False, choices=list(WHO.items()))
    away = forms.ChoiceField(label="Not seen for", required=False, choices=list(AWAY.items()))
    often = forms.ChoiceField(label="How often they come", required=False, choices=[("", "Any")] + [
        (k, v[0]) for k, v in OFTEN.items()])
    weekday = forms.ChoiceField(label="Services on", required=False, choices=[("", "Any day")] + [
        (str(n), DAYS[n]) for n in (6, 0, 1, 2, 3, 4, 5)])
    time_from = forms.TimeField(label="Checked in from", required=False)
    time_to = forms.TimeField(label="Checked in until", required=False)
    least = forms.IntegerField(
        label="Fewest check-ins for a service", required=False, min_value=1, max_value=1000,
        help_text="Raise this to ignore days when only a card or two was scanned.")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["sort"].choices = [(k, v[0]) for k, v in SORTS.items()]
        self.fields["columns"].choices = [(k, v[0]) for k, v in COLUMNS.items()]
        this_year = timezone.localdate().year
        first = min([d.year for d in Attendance.objects.exclude(scanned_at=None).order_by(
            "scanned_at").values_list("scanned_at", flat=True)[:1]] + [this_year])
        self.fields["year"].choices = [(str(y), str(y)) for y in range(this_year, first - 1, -1)]
        for name in ("day", "start", "end"):
            self.fields[name].widget = forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"})
        for name in ("time_from", "time_to"):
            self.fields[name].widget = forms.TimeInput(format="%H:%M", attrs={"type": "time"})

    def clean(self):
        data = super().clean()
        start, end = data.get("start"), data.get("end")
        if data.get("when") == "dates" and start and end and start > end:
            self.add_error("end", "This must not be before “From”.")
        start, end = data.get("time_from"), data.get("time_to")
        if start and end and start > end:
            self.add_error("time_to", "This must not be before “Checked in from”.")
        if (start or end) and data.get("who") in ("missed", "never"):
            self.add_error("who", "People who did not come have no check-in time. Clear the times or change this.")
        return data

    def dates(self):
        """(first, last) day of the chosen period; None means open."""
        data = self.cleaned_data
        when, day = data["when"] or "week", data["day"] or timezone.localdate()
        if when == "week":  # Monday to Sunday
            first = day - timedelta(days=day.weekday())
            return first, first + timedelta(days=6)
        if when == "month":
            first = day.replace(day=1)
            return first, first + relativedelta(months=1, days=-1)
        if when == "year":
            year = int(data["year"] or timezone.localdate().year)
            return date(year, 1, 1), date(year, 12, 31)
        return (data["start"], data["end"]) if when == "dates" else (None, None)

    def filters(self):
        data, (first, last) = self.cleaned_data, self.dates()
        shown = lists.shown
        if first and last:
            period = f"{shown(first)} to {shown(last)}"
        else:
            period = f"From {shown(first)}" if first else f"Up to {shown(last)}" if last else "All time"
        found = [("Dates", [period])] + [
            (self.fields[n].label, self.chosen(n)) for n in ("who", "away", "often", "weekday") if data[n]]
        start, end = data["time_from"], data["time_to"]
        if start or end:
            found.append(("Checked in", [" ".join(
                ([f"from {clock(start)}"] if start else []) + ([f"until {clock(end)}"] if end else []))]))
        if (data["least"] or 1) > 1:
            found.append(("Service days", [f"{data['least']} or more check-ins"]))
        return found + super().filters()


def local(moment):
    """The attendance table keeps times without a time zone; a new database keeps them with one."""
    return timezone.localtime(moment).replace(tzinfo=None) if timezone.is_aware(moment) else moment


def read_scans():
    """(member -> day -> first check-in time, (branch, day) -> how many people came)."""
    scans, crowd = defaultdict(dict), Counter()
    for member, branch, moment in Attendance.objects.exclude(scanned_at=None).order_by(
            "scanned_at").values_list("member", "member__church_branch", "scanned_at"):
        moment = local(moment)
        if moment.date() not in scans[member]:
            scans[member][moment.date()] = moment
            crowd[branch, moment.date()] += 1
            if branch is not None:
                crowd[None, moment.date()] += 1  # members without a branch are measured against every service
    return scans, crowd


def expected_days(m, mine, attended, services):
    """The services this member could have come to: none from before they were registered."""
    known = lists.registered_on(m)
    since = min([known, *mine]) if known else None
    # Being there always counts, even on a day too small to be a service
    return {d for d in services if not since or d >= since} | attended


def percent(came, held):
    return max(int(100 * came / held), 1 if came else 0) if held else None


def find_people(form):
    """(members to list, summary of everyone who matches the member filters)."""
    data, today = form.cleaned_data, timezone.localdate()
    first, last = form.dates()
    scans, crowd = read_scans()
    services = defaultdict(set)
    for (branch, day), number in crowd.items():
        if number >= (data["least"] or 1) and (not data["weekday"] or day.weekday() == int(data["weekday"])):
            services[branch].add(day)

    def in_period(day):
        return (not first or day >= first) and (not last or day <= last)

    everyone, days = lists.find_members(form), set()
    for m in everyone:
        mine = scans.get(m.pk, {})
        attended = {d for d in mine if not data["weekday"] or d.weekday() == int(data["weekday"])}
        expected = expected_days(m, mine, attended, services[m.church_branch_id])
        m.visits = [mine[d] for d in sorted(attended) if in_period(d)]
        m.held = sum(in_period(d) for d in expected)
        days |= {d for d in expected & services[m.church_branch_id] if in_period(d)}
        m.last_seen = max(mine, default=None)
        m.years = sorted({d.year for d in mine})
        m.missed_in_a_row = sum(not m.last_seen or d > m.last_seen for d in expected)
        m.rate = percent(len(m.visits), m.held)
        m.often = next((k for k, v in OFTEN.items() if m.rate >= v[1]), None) if m.held else None

    def wanted(m):
        start, end = data["time_from"], data["time_to"]
        if start or end:
            if not any((not start or t.time() >= start) and (not end or t.time().replace(second=0, microsecond=0) <= end)
                       for t in m.visits):
                return False
        if data["away"] and not (m.last_seen and (today - m.last_seen).days >= int(data["away"])):
            return False
        if data["often"] and m.often != data["often"]:
            return False
        return {"": True, "came": bool(m.visits), "missed": bool(m.held and not m.visits),
                "some": m.held > len(m.visits), "never": not m.last_seen}[data["who"]]

    people = [m for m in everyone if wanted(m)]
    order = SORTS[data["sort"] or "name"][1]
    if order:
        people.sort(key=order)
    return people, {
        "services": len(days), "came": sum(bool(m.visits) for m in everyone),
        "missed": sum(bool(m.held and not m.visits) for m in everyone),
    }


def one_person(m, year=None, least=1):
    """One member's attendance: a summary of every year, and the chosen year month by month."""
    scans, crowd = read_scans()
    mine, today = scans.get(m.pk, {}), timezone.localdate()
    services = {day for (branch, day), number in crowd.items() if branch == m.church_branch_id and number >= least}
    if m.is_deceased:  # nobody is absent after they died
        end = m.date_of_death or max(mine, default=None)
        services = {d for d in services if end and d <= end}
    expected = expected_days(m, mine, set(mine), services)

    def summary(days):
        came = sum(d in mine for d in days)
        return {"held": len(days), "came": came, "missed": len(days) - came, "rate": percent(came, len(days))}

    years = [{"year": y, **summary([d for d in expected if d.year == y])}
             for y in sorted({d.year for d in expected}, reverse=True)]
    chosen = next((y for y in years if y["year"] == year), years[0] if years else None)
    months = []
    if chosen:
        for number in range(12, 0, -1):
            days = sorted((d for d in expected if (d.year, d.month) == (chosen["year"], number)), reverse=True)
            if days:
                months.append({"name": date(chosen["year"], number, 1), **summary(days), "days": [{
                    "day": d, "time": clock(mine[d]) if d in mine else "",
                    "monday": d - timedelta(days=d.weekday()), "sunday": d + timedelta(days=6 - d.weekday()),
                } for d in days]})
        m.visits = [t for d, t in mine.items() if d.year == chosen["year"]]
        chosen["usual"] = usual_time(m)
    last = max(mine, default=None)
    return {
        "years": years, "chosen": chosen, "months": months, "total": summary(expected),
        "first_seen": min(mine, default=None), "last_seen": last,
        "away": how_long(last, today) if last and not m.is_deceased else "",
    }


def shortcuts():
    """Ready-made lists: (label, address after the ?)."""
    today = timezone.localdate()
    week, last_week = {"when": "week", "day": today}, {"when": "week", "day": today - timedelta(days=7)}
    found = [
        ("Came this week", {**week, "who": "came", "sort": "name", "columns": USUAL_COLUMNS + ["checkins"]}),
        ("Missed this week", {**week, "who": "missed", "sort": "away", "columns": CONTACT_COLUMNS}),
        ("Missed last week", {**last_week, "who": "missed", "sort": "away", "columns": CONTACT_COLUMNS}),
        ("Stopped coming (4 weeks or more)", {"when": "all", "away": "28", "sort": "away", "columns": CONTACT_COLUMNS}),
        ("Never checked in", {"when": "all", "who": "never", "sort": "name",
                              "columns": ["surname", "names", "phone", "emergency", "kin", "branch"]}),
    ]
    return [(label, urlencode(query, doseq=True)) for label, query in found]
