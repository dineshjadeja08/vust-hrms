from types import SimpleNamespace
from collections import Counter
from datetime import timedelta, datetime
from decimal import Decimal
from urllib.parse import urlencode
from django.db.models import Q
from .models import Applicant, Event, Line, Leave
from .workflows import attendance


def roster(team, today):
    return team.filter(Q(joined__isnull=True) | Q(joined__lte=today), status="Active")


def navigation(ctx):
    me, hr, jobs = ctx["me"], ctx["hr"], ctx["jobs"]
    groups = [("Workspace", [("layout-dashboard", "Dashboard", "/", "home")])]
    workforce = [
        (
            "contact",
            "People Directory" if ctx["lead"] else "My Profile",
            "/people/" if ctx["lead"] else f"/people/{me.pk}/",
            "people",
        )
    ]
    if ctx["lead"]:
        workforce.extend(
            [
                ("users", "Teams", "/teams/", "teams"),
                (
                    "briefcase-business",
                    "Contractors",
                    "/people/?employment=Contractor",
                    "contractors",
                ),
            ]
        )
    groups.append(("Workforce", workforce))
    if "Hiring" in ctx["nav"]:
        groups.append(
            (
                "Talent",
                [
                    ("user-check", "Hiring & ATS", "/hiring/", "hiring"),
                    (
                        "briefcase-business",
                        "Job Openings",
                        "/hiring/?openings=1",
                        "openings",
                    ),
                ],
            )
        )
    groups.append(
        (
            "Operations",
            [
                ("clock", "Time & Leave", "/leave/", "leave"),
                ("calendar-days", "Attendance", "/time/", "time"),
            ],
        )
    )
    finance = [("wallet", "My Payslips", "/payroll/?slips=1", "slips")]
    if ctx["pay"]:
        finance.insert(0, ("credit-card", "Payroll Runs", "/payroll/", "payroll"))
    groups.append(("Financials", finance))
    if hr:
        groups.append(
            (
                "Governance",
                [
                    (
                        "chart-no-axes-column",
                        "Reports & Analytics",
                        "/reports/",
                        "reports",
                    ),
                    ("file-text", "Audit Trail", "/audit/", "audit"),
                    ("settings", "Rules & Settings", "/settings/", "settings"),
                ],
            )
        )
    area = ctx["area"]
    active = {
        "edit": "people",
        "bulk": "people",
        "profile": "people",
        "rules": "settings",
        "review": "payroll",
        "create": "payroll",
        "prepare": "payroll",
    }.get(area, area)
    params = ctx["r"].GET
    if area == "people" and params.get("employment") == "Contractor":
        active = "contractors"
    if area == "payroll" and (params.get("slips") or not ctx["pay"]):
        active = "slips"
    if area == "hiring" and params.get("openings"):
        active = "openings"
    return groups, active


def departments(team):
    counts = Counter(x.department or "Unassigned" for x in team)
    result = []
    offset = 0
    for i, (name, n) in enumerate(counts.most_common()):
        pct = n * 100 / sum(counts.values())
        result.append(
            dict(
                label=name,
                count=n,
                pct=pct,
                offset=-offset,
                color=i % 6,
                url=(
                    "/people/?" + urlencode({"department": name, "current": "1"})
                    if name != "Unassigned"
                    else "/people/?unassigned=1&current=1"
                ),
            )
        )
        offset += pct
    return result


def history(staff, today, months):
    dated = [x for x in staff if x.joined]
    if not dated:
        return {}
    limit = today
    data = []
    for k in range(months):
        buckets = Counter(x.employment for x in dated if x.joined <= limit)
        n = sum(buckets.values())
        f = buckets["Full time"]
        c = buckets["Contractor"]
        data.insert(0, dict(month=limit, total=n, segments=[f, c, n - f - c]))
        limit = limit.replace(day=1) - timedelta(days=1)
    step = max(1, (len(dated) + 3) // 4)
    top = step * 4
    for i, d in enumerate(data):
        d["left"] = (i + 0.5) * 100 / months
        d["height"] = d["total"] * 100 / top
        d["bars"] = [x * 100 / max(d["total"], 1) for x in d["segments"]]
    return dict(
        series=data,
        ticks=[step * x for x in reversed(range(5))],
        points=" ".join(f"{d['left']:.3f},{100-d['height']:.3f}" for d in data),
        undated=len(staff) - len(dated),
    )


def overview(ctx):
    me, org, today, team, request = [
        ctx[x] for x in ("me", "org", "today", "team", "r")
    ]
    current = roster(team, today)
    staff = list(current)
    n = len(staff)
    months = {"6": 6, "12": 12, "24": 24}.get(request.GET.get("months"), 12)
    records = attendance(SimpleNamespace(GET={}), me)["records"]
    ids = {x.pk for x in staff}
    states = Counter(
        status for person, day, status, p, fix in records if person.pk in ids
    )
    present = sum(states[i] for i in ("Present", "Late", "Half-day"))
    jobs = ctx["jobs"].filter(active=True)
    applicants = Applicant.objects.filter(job__in=jobs).exclude(
        stage__in=["Declined", "Hired"]
    )
    run = ctx["runs"].filter(final=False).first()
    lines = list(Line.objects.filter(run=run, person__in=current)) if run else []
    reviewed = sum(not x.problem for x in lines)
    upcoming = (
        ctx["queue"]
        .filter(state="Approved", end__gte=today)
        .select_related("person__user")
        .order_by("start")
    )
    result = dict(
        current_count=n,
        fulltime=sum(p.employment == "Full time" for p in staff),
        contractors=sum(p.employment == "Contractor" for p in staff),
        present=present,
        attendance_pct=round(100 * present / n, 1) if n else 0,
        away=states["On leave"],
        late=states["Late"],
        open_jobs=jobs.count(),
        candidate_total=applicants.count(),
        interviews=applicants.filter(stage="Interview").count(),
        draft=run,
        period_label=(
            datetime.strptime(run.period, "%Y-%m").strftime("%b %Y")
            if run
            and len(run.period) == 7
            and run.period[:4].isdigit()
            and run.period[:4] != "0000"
            and run.period[4] == "-"
            and run.period[5:] in [f"{i:02d}" for i in range(1, 13)]
            else getattr(run, "period", "")
        ),
        ready=reviewed,
        progress=round(100 * reviewed / n) if n else 0,
        estimated=sum((l.net for l in lines), Decimal(0)),
        groups=departments(staff),
        months=months,
        upcoming=upcoming[:4],
        new_staff=team.filter(joined__gt=today).count(),
        recent=(
            Event.objects.filter(actor__org=org)
            .select_related("actor__user")
            .order_by("-created")[:4]
            if ctx["hr"]
            else []
        ),
        decisions=ctx["pending"].select_related("person__user").order_by("start")[:6],
    )
    result.update(history(staff, today, months))
    return result


def search(ctx):
    q = ctx["r"].GET.get("q", "").strip()[:120]
    if not q:
        return {"query": ""}
    rows = ctx["team"]
    for word in q.split()[:6]:
        rows = rows.filter(
            Q(user__first_name__icontains=word)
            | Q(user__last_name__icontains=word)
            | Q(user__username__icontains=word)
            | Q(department__icontains=word)
            | Q(title__icontains=word)
        )
    return dict(
        query=q,
        found=rows[:25],
        applications=Applicant.objects.filter(
            job__in=ctx["jobs"], name__icontains=q
        ).select_related("job")[:15],
        periods=ctx["runs"].filter(period__icontains=q)[:12],
        personal=ctx["documents"].filter(run__period__icontains=q)[:12],
    )
