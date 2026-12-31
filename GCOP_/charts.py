"""The dashboard's charts: counts only, never names.

Someone sees a chart only if they can open the page with the same information,
and only for the branches they see there.
"""
import math
from collections import Counter
from datetime import timedelta

from dateutil.relativedelta import relativedelta
from django.db.models import Count
from django.utils import timezone

from .access import branches_for, pages_for
from .attendance_list import local
from .member_list import age, tidy
from .models import Attendance, Joinedgroups, Member

WEEKS, MONTHS, MOST_BARS, MOST_SLICES = 8, 12, 8, 5
AGES = [("Under 13", 0, 12), ("13–17", 13, 17), ("18–35", 18, 35), ("36–59", 36, 59), ("60+", 60, 999)]
WIDTH, TOP, FLOOR = 280, 26, 180  # of the drawing: the tallest bar goes from FLOOR up to TOP


def chart(kind, title, note, items):
    """kind: line, column, bar or pie. items: [(label, number, full label)]. Works out where everything is drawn."""
    bars = [{"label": label, "number": number, "full": full} for label, number, full in items]
    found = {"kind": kind, "title": title, "note": note, "bars": bars}
    most, total = max((b["number"] for b in bars), default=0), sum(b["number"] for b in bars)
    if not most:
        return found | {"bars": []}
    if kind == "pie":
        done = 0
        for n, b in enumerate(bars, 1):
            share = b["number"] / total
            b |= {"color": n, "path": slice_path(done, done + share) if share else "",
                  "percent": f"{100 * share:.0f}%" if share >= 0.01 or not share else "under 1%"}
            done += share
    elif kind == "bar":
        found["height"] = 28 * len(bars)
        for n, b in enumerate(bars):
            length = max(2, 125 * b["number"] / most)
            b |= {"short": b["label"] if len(b["label"]) <= 16 else b["label"][:15].rstrip() + "…",
                  "row": 28 * n, "middle": 28 * n + 18, "path": rounded_bar(110, 28 * n + 5, length, 18),
                  "end": f"{116 + length:.1f}"}
    else:
        slot = WIDTH / len(bars)
        for n, b in enumerate(bars):
            x, y = slot * (n + 0.5), FLOOR - (FLOOR - TOP) * b["number"] / most
            if b["number"]:
                y = min(y, FLOOR - 2)
            # With many bars, name every second one (the newest always) so the words can be large
            words = b["label"].split() if len(bars) <= 8 or (len(bars) - n) % 2 else []
            b |= {"tick": [(word, FLOOR + 16 + 14 * row) for row, word in enumerate(words)], "left": f"{slot * n:.1f}", "x": f"{x:.1f}", "y": f"{y:.1f}", "above": f"{y - 8:.1f}",
                  "path": rounded_column(x, y, min(22, slot * 0.65)) if b["number"] else ""}
        found["slot"] = f"{slot:.1f}"
        found["line"] = " ".join(f"{b['x']},{b['y']}" for b in bars)
        found["area"] = f"{bars[0]['x']},{FLOOR} {found['line']} {bars[-1]['x']},{FLOOR}"
    return found


def slice_path(start, end):
    """A piece of a circle; start and end are shares of the whole, clockwise from the top."""
    if end - start > 0.9999:
        return "M100 4A96 96 0 1 1 99.99 4Z"
    points = [(100 + 96 * math.sin(2 * math.pi * p), 100 - 96 * math.cos(2 * math.pi * p)) for p in (start, end)]
    (x1, y1), (x2, y2) = points
    return f"M100 100L{x1:.2f} {y1:.2f}A96 96 0 {int(end - start > 0.5)} 1 {x2:.2f} {y2:.2f}Z"


def rounded_column(x, y, width):
    left, r = x - width / 2, min(4, FLOOR - y)
    return (f"M{left:.1f} {FLOOR}V{y + r:.1f}q0 {-r:.1f} {r:.1f} {-r:.1f}h{width - 2 * r:.1f}"
            f"q{r:.1f} 0 {r:.1f} {r:.1f}V{FLOOR}Z")


def rounded_bar(x, y, length, height):
    r = min(4, length)
    return f"M{x} {y}h{length - r:.1f}q{r:.1f} 0 {r:.1f} {r:.1f}v{height - 2 * r:.1f}q0 {r:.1f} {-r:.1f} {r:.1f}H{x}Z"


def biggest(counts, most, others=None):
    """The largest first. With others, the rest are added together under that name."""
    ranked = sorted(counts.items(), key=lambda c: (-c[1], c[0]))
    if len(ranked) > most and others:
        ranked = ranked[:most - 1] + [(others, sum(n for _, n in ranked[most - 1:]))]
    return [(name, number, name) for name, number in ranked[:most]]


def attendance_chart(scans, today):
    monday = today - timedelta(days=today.weekday())
    weeks = [monday - timedelta(weeks=n) for n in range(WEEKS - 1, -1, -1)]
    came = set()  # each member once a week, however many services they came to
    for member, moment in scans.filter(scanned_at__date__gte=weeks[0]).values_list("member", "scanned_at"):
        day = local(moment).date()
        came.add((day - timedelta(days=day.weekday()), member))
    counts = Counter(week for week, _ in came)
    return chart("line", "Attendance by week", "Members who checked in at least once, by the Monday each week starts.", [
        (f"{w.day} {w:%b}", counts[w], f"Week of {w.day} {w:%B %Y}") for w in weeks])


def deceased_chart(members):
    counts = Counter(members.values_list("is_deceased", flat=True))
    return chart("pie", "Living and deceased members", "Share of everyone ever registered.", [
        (label, counts[value], label) for label, value in (("Living", False), ("Deceased", True))])


def member_charts(everyone, today):
    members = everyone.filter(is_deceased=False)
    first = today.replace(day=1)
    months = [first - relativedelta(months=n) for n in range(MONTHS - 1, -1, -1)]
    joined, ages, genders, branches = Counter(), Counter(), Counter(), Counter()
    for created, born, gender, branch in members.values_list(
            "created_at", "date_of_birth", "gender", "church_branch__branch_name"):
        if created:
            joined[local(created).date().replace(day=1)] += 1
        years = age(born)
        ages[next((label for label, low, high in AGES if years is not None and low <= years <= high), "Unknown")] += 1
        genders[tidy(gender).capitalize() or "Not recorded"] += 1
        branches[tidy(branch) or "No branch recorded"] += 1
    groups = {tidy(name): number for name, number in Joinedgroups.objects.filter(
        member__in=members, group__isnull=False).values_list("group__group_name").annotate(
        Count("member", distinct=True))}
    labels = [label for label, _, _ in AGES] + (["Unknown"] if ages["Unknown"] else [])
    found = [
        chart("column", "New members by month", "Registrations in the last 12 months.", [
            (f"{m:%b}", joined[m], f"{m:%B %Y}") for m in months]),
        chart("column", "Members by age", "Age in years.", [(a, ages[a], a) for a in labels]),
        chart("bar", "Largest church groups", "Someone in several groups is counted in each.", biggest(groups, MOST_BARS)),
        chart("pie", "Members by gender", "", biggest(genders, MOST_SLICES, "Other")),
        deceased_chart(everyone),
    ]
    if len(branches) > 1:
        found.append(chart("pie", "Members by branch", "", biggest(branches, MOST_SLICES, "Other branches")))
    return found


def charts_for(user):
    today, pages, found = timezone.localdate(), pages_for(user), []

    def own(rows, field, page):
        branches = branches_for(user, page)
        return rows if branches is None else rows.filter(**{f"{field}__in": branches})

    page = next((p for p in ("attendance_list", "attendance") if p in pages), None)
    if page:
        found.append(attendance_chart(own(Attendance.objects.all(), "member__church_branch", page), today))
    if "member_list" in pages:
        found += member_charts(own(Member.objects.all(), "church_branch", "member_list"), today)
    return found
