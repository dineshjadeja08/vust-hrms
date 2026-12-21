import csv
from datetime import datetime
from io import BytesIO
from django.core.paginator import Paginator
from django.http import HttpResponse
from django.utils.timezone import localdate
from reportlab.pdfgen.canvas import Canvas
from reportlab.lib.pagesizes import A4, landscape
from .models import Leave, Member, Punch, Shift
from .policy import HR, require, log


def download(me, filename, head, body):
    require(me.org.export_enabled)
    output = HttpResponse(
        content_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}.csv"'},
    )
    output.write("\ufeff")
    writer = csv.writer(output)
    writer.writerow(head)
    for row in body:
        writer.writerow(
            [
                (
                    "'" + v
                    if isinstance(v, str)
                    and v.lstrip().startswith(("=", "+", "-", "@"))
                    else v
                )
                for v in row
            ]
        )
    log(me, "Downloaded " + filename + " CSV")
    return output


def pages(r, items):
    size = r.GET.get("size", "10")
    size = int(size) if size in ("8", "10", "25", "50") else 10
    return Paginator(items, size).get_page(r.GET.get("page"))


def directory(r, me, team, rows):
    today = localdate()
    away = Leave.objects.filter(
        person__in=team, state="Approved", start__lte=today, end__gte=today
    ).values_list("person_id", flat=True)
    choices = [
        ("all", "All Employees", rows),
        ("full", "Full-Time", rows.filter(employment="Full time")),
        ("contract", "Contractors", rows.filter(employment="Contractor")),
        ("new", "Onboarding", rows.filter(onboarded=False, status="Active")),
        ("away", "On Leave", rows.filter(pk__in=away)),
        ("inactive", "Inactive", rows.exclude(status="Active")),
    ]
    tab = r.GET.get("tab", "all")
    rows = next((rs for key, label, rs in choices if key == tab), rows)
    order = r.GET.get("sort", "user__first_name")
    if order not in [
        "user__first_name",
        "department",
        "location",
        "title",
        "employment",
        "status",
    ]:
        order = "user__first_name"
    rows = rows.order_by(order, "pk")
    if r.GET.get("csv") or "csv" in r.POST:
        require(me.role in HR)
        if r.method == "POST":
            ids = set(r.POST.getlist("member"))
            rows = rows.filter(pk__in=ids)
            require(ids and len(ids) == rows.count())
        return download(
            me,
            "directory",
            ["Employee", "Title", "Department", "Location", "Employment", "Status"],
            [
                (str(p), p.title, p.department, p.location, p.employment, p.status)
                for p in rows
            ],
        )
    page = pages(r, rows)
    managers = {p.pk: str(p) for p in team.filter(pk__in=[p.manager_id for p in page])}
    away = set(away)
    for p in page:
        p.supervisor = managers.get(p.manager_id, "—")
        p.display_status = (
            p.status
            if p.status != "Active"
            else (
                "On leave"
                if p.pk in away
                else "Onboarding" if not p.onboarded else "Active"
            )
        )
    return dict(
        page=page,
        tab=tab,
        tabs=[(key, label, rs.count()) for key, label, rs in choices],
        headings=[
            ("user__first_name", "Employee"),
            ("title", "Role & Title"),
            ("department", "Department"),
            ("location", "Location"),
            ("", "Manager"),
            ("employment", "Employment Type"),
            ("status", "Status"),
        ],
    )


def ledger(r, me, run, lines, missing):
    org = me.org
    try:
        start = datetime.strptime(run.period, "%Y-%m").date()
    except ValueError:
        start = None
    ids = [x.person_id for x in lines]
    durations = {}
    if start:
        filters = {
            "person_id__in": ids,
            "person__org": org,
            "day__year": start.year,
            "day__month": start.month,
        }
        shifts = {
            (x.person_id, x.day): datetime.combine(x.day, x.end)
            - datetime.combine(x.day, x.start)
            for x in Shift.objects.filter(**filters)
        }
        for p in Punch.objects.filter(**filters, departure__isnull=False):
            duration = p.departure - p.arrival
            regular = min(duration, shifts.get((p.person_id, p.day), duration))
            reg, extra = durations.get(p.person_id, (0, 0))
            durations[p.person_id] = (
                reg + regular.total_seconds() / 3600,
                extra + (duration - regular).total_seconds() / 3600,
            )
    for line in lines:
        line.regular, line.overtime = [
            f"{x:.1f}h" for x in durations.get(line.person_id, ())
        ] or ("—", "—")
    query = r.GET.get("q", "").strip()
    dept = r.GET.get("dept", "")
    status = r.GET.get("status", "")
    tab = r.GET.get("tab", "all")
    categories = [
        ("all", "All Employees", lines),
        ("flags", "Flagged Exceptions", [x for x in lines if x.problem]),
        ("ot", "Overtime", [x for x in lines if x.overtime not in ("—", "0.0h")]),
        ("full", "Full-Time", [x for x in lines if x.person.employment == "Full time"]),
        (
            "contract",
            "Contractors",
            [x for x in lines if x.person.employment == "Contractor"],
        ),
    ]
    subset = next((rs for k, label, rs in categories if k == tab), lines)
    visible = [
        l
        for l in subset
        if query.lower() in str(l.person).lower()
        and (not dept or dept == l.person.department)
        and (not status or (status == "flagged") == bool(l.problem))
    ]
    head = [
        "Employee",
        "Regular hours",
        "Overtime",
        "Gross INR",
        "Deductions",
        "Employer",
        "Net INR",
        "Status",
    ]
    body = [
        (
            str(l.person),
            l.regular,
            l.overtime,
            l.gross,
            l.deductions,
            l.employer,
            l.net,
            "Flagged" if l.problem else "Ready",
        )
        for l in visible
    ]
    if r.GET.get("file") == "statutory":
        fields = {
            "inputs": [
                "basic",
                "hra",
                "variable",
                "allowances",
                "pf_base",
                "esi_base",
                "reference",
            ],
            "deductions": [
                "Employee PF",
                "Employee ESI",
                "Professional tax",
                "TDS",
                "Other deductions",
            ],
            "employer": ["Employer PF", "Employer ESI", "Other employer costs"],
        }
        return download(
            me,
            "statutory-" + run.period,
            ["ID", "Name", "Gross", "Net", "Review"]
            + [k for keys in fields.values() for k in keys],
            [
                [
                    line.person_id,
                    str(line.person),
                    line.gross,
                    line.net,
                    line.problem
                    or ("Reviewed" if line.breakdown.get("reviewer") else "Unverified"),
                ]
                + [
                    line.breakdown.get(group, {}).get(k, "")
                    for group, keys in fields.items()
                    for k in keys
                ]
                for line in lines
            ],
        )
    if r.GET.get("file") == "bank":
        return download(
            me,
            "bank-transfer-" + run.period,
            ["Employee ID", "Name", "Email", "Department", "Period", "Net Pay (INR)", "Status"],
            [
                [
                    l.person_id,
                    str(l.person),
                    l.person.user.email,
                    l.person.department,
                    run.period,
                    f"{l.net:.2f}",
                    "Flagged" if l.problem else "Ready",
                ]
                for l in visible
            ],
        )
    if r.GET.get("file") == "csv":
        return download(me, "payroll-" + run.period, head, body)
    if r.GET.get("file") == "pdf":
        require(org.export_enabled)
        stream = BytesIO()
        pdf = Canvas(stream, pagesize=landscape(A4))
        for i in range(0, max(1, len(body)), 21):
            pdf.setFont("Helvetica-Bold", 15)
            pdf.drawString(
                38,
                550,
                f"{str(org)[:42]} / {run.period} / "
                + ("Final" if run.final else "Draft preview")
                + " / INR",
            )
            for j, row in enumerate([head, *body[i : i + 21]]):
                pdf.setFont("Helvetica" if j else "Helvetica-Bold", 9)
                for col, (x, val) in enumerate(
                    zip([38, 200, 290, 372, 465, 555, 650, 750], row)
                ):
                    pdf.drawString(x, 516 - j * 22, str(val)[: 28 if col == 0 else 16])
            pdf.showPage()
        pdf.save()
        log(me, "Downloaded register PDF " + run.period)
        return HttpResponse(
            stream.getvalue(),
            content_type="application/pdf",
            headers={"Content-Disposition": 'attachment; filename="register.pdf"'},
        )
    return dict(
        period=start,
        tab=tab,
        query=query,
        dept=dept,
        status=status,
        departments=sorted({l.person.department for l in lines if l.person.department}),
        page=pages(r, visible),
        tabs=[(k, label, len(rs)) for k, label, rs in categories],
        flags=len(categories[1][2]) + (missing.count() if not run.final else 0),
    )
