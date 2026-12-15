from datetime import timedelta
from django import forms
from django.contrib import messages
from django.http import HttpResponse, JsonResponse, Http404
from django.shortcuts import get_object_or_404 as get, redirect
from django.db.models import Q
from django.utils.timezone import localdate, localtime
from .models import (
    Opening,
    Applicant,
    Note,
    Document,
    STAGES,
    Member,
    Organization,
    Holiday,
    DayRecord,
    Run,
    Line,
    Report,
    Snapshot,
    Leave,
    Punch,
    Event,
)
from .policy import require, HR, PAY, jobs_for, people, log, identity, transaction


def choices(values):
    return [(v, v) for v in values]


def staff(me):
    return Member.objects.filter(org=me.org, status="Active").select_related("user")


def save_doc(r, me, **target):
    file = r.FILES.get("pdf")
    if not file:
        return
    require(0 < file.size <= 3000000)
    data = file.read()
    require(data.startswith(b"%PDF-"))
    Document.objects.create(owner=me, title=file.name[:100], data=data, **target)
    log(me, "Added private document")


class OpeningForm(forms.Form):
    department = forms.CharField(max_length=70, required=False)
    title = forms.CharField(max_length=120)
    manager = forms.ModelChoiceField(
        Member.objects.none(), required=False, label="Hiring manager"
    )
    interviewer = forms.ModelChoiceField(Member.objects.none(), required=False)


class CandidateForm(forms.Form):
    tags = forms.CharField(max_length=90, required=False, label="Skills or tags")
    source = forms.CharField(max_length=60, required=False)
    job = forms.ModelChoiceField(Opening.objects.none())
    name = forms.CharField(max_length=120)
    email = forms.EmailField()
    pdf = forms.FileField(label="Résumé PDF · 3 MB maximum", required=False)


def hiring(r, me, key):
    jobs = jobs_for(me)
    recruiter = me.role in HR or me.recruiting == "Recruiter"
    candidates = Applicant.objects.filter(job__in=jobs).select_related("job")
    action = r.POST.get("action")
    if key:
        person = get(candidates, pk=key)
        manage = recruiter or person.job.manager_id == me.pk
        kinds = ["Feedback"] + (["Notes", "Communication"] if manage else [])
        if action == "move":
            require(manage and r.POST.get("stage") in STAGES)
            person.stage = r.POST["stage"]
            person.save()
            log(me, f"Candidate #{key} moved to {person.stage}")
            return redirect(r.path)
        if action == "note":
            text = r.POST.get("body", "").strip()
            require(text and r.POST.get("kind") in kinds)
            Note.objects.create(
                candidate=person, actor=me, body=text, kind=r.POST["kind"]
            )
            log(me, f'Added {r.POST["kind"]} to candidate #{key}')
            return redirect(r.path)
        notes = Note.objects.filter(
            candidate=person, actor__org=me.org, kind__in=kinds
        ).order_by("-created")
        if not manage:
            notes = notes.filter(actor=me)
        return dict(
            candidate=person,
            manage=manage,
            notes=notes,
            kinds=kinds,
            stages=STAGES,
            files=Document.objects.filter(owner__org=me.org, candidate=person),
            title=person.name,
        )
    opening = OpeningForm(r.POST if action == "open" else None)
    for name in ("manager", "interviewer"):
        opening.fields[name].queryset = staff(me)
    application = CandidateForm(
        r.POST if action == "add" else None, r.FILES if action == "add" else None
    )
    application.fields["job"].queryset = jobs.filter(active=True)
    if action:
        require(recruiter)
        if action == "open" and opening.is_valid():
            job = Opening.objects.create(
                org=me.org, recruiter=me, **opening.cleaned_data
            )
            log(me, f"Opened job #{job.pk}")
            return redirect(r.path)
        if action == "add" and application.is_valid():
            data = application.cleaned_data.copy()
            data.pop("pdf")
            if candidates.filter(job=data["job"], email__iexact=data["email"]).exists():
                application.add_error("email", "Already applied to this role.")
            else:
                person = Applicant.objects.create(applied=localdate(), **data)
                save_doc(r, me, candidate=person)
                log(me, f"Added candidate #{person.pk}")
                return redirect("/hiring/" + str(person.pk) + "/")
    if r.GET.get("openings"):
        jobs = jobs.filter(active=True)
    if r.GET.get("pipeline"):
        candidates = candidates.filter(job__active=True).exclude(
            stage__in=["Hired", "Declined"]
        )
    if r.GET.get("job"):
        candidates = candidates.filter(job=get(jobs, pk=r.GET["job"]))
    selected_stage = r.GET.get("stage", "")
    if selected_stage:
        candidates = candidates.filter(stage=selected_stage)
    if r.GET.get("q"):
        candidates = candidates.filter(name__icontains=r.GET["q"])
    if r.GET.get("department"):
        candidates = candidates.filter(job__department=r.GET["department"])
    recruiters = Member.objects.filter(
        org=me.org, pk__in=jobs.values("recruiter_id")
    ).select_related("user")
    if r.GET.get("recruiter"):
        candidates = candidates.filter(
            job__recruiter=get(recruiters, pk=r.GET["recruiter"])
        )
    return dict(
        title="Job Openings" if r.GET.get("openings") else "Hiring Pipeline",
        recruiters=recruiters,
        stages=STAGES,
        depts=jobs.exclude(department="")
        .values_list("department", flat=True)
        .distinct(),
        recruiter=recruiter,
        opening=opening,
        application=application,
        jobs=jobs,
        candidates=candidates,
        columns=[(s, candidates.filter(stage=s)) for s in STAGES],
    )


class JobDetails(forms.ModelForm):
    manager = forms.ModelChoiceField(Member.objects.none(), required=False)
    joined = forms.DateField(
        required=False, widget=forms.DateInput(attrs={"type": "date"})
    )
    recruiting = forms.ChoiceField(
        choices=[("", "Assigned openings only"), ("Recruiter", "Recruiter")],
        required=False,
    )

    class Meta:
        model = Member
        fields = [
            "title",
            "department",
            "location",
            "employment",
            "joined",
            "manager",
            "role",
            "recruiting",
        ]


class Rules(forms.ModelForm):
    late_after = forms.TimeField(
        required=False, widget=forms.TimeInput(attrs={"type": "time"})
    )

    class Meta:
        model = Organization
        fields = ["leave_types", "late_after", "monthly", "manager_first", "retention"]
        labels = {
            "leave_types": "Leave categories separated by commas (shared allowance)",
            "monthly": "Accrue annual leave monthly",
            "manager_first": "Only assigned managers may approve when assigned",
            "retention": "Days to keep report snapshots",
        }


class Festival(forms.ModelForm):
    class Meta:
        model = Holiday
        fields = ["name", "day"]
        widgets = {"day": forms.DateInput(attrs={"type": "date"})}


class Period(forms.Form):
    period = forms.RegexField(
        r"^[0-9]{4}-(0[1-9]|1[0-2])$", widget=forms.TextInput(attrs={"type": "month"})
    )


class PayForm(forms.ModelForm):
    person = forms.ModelChoiceField(Member.objects.none())

    class Meta:
        model = Line
        fields = ["person", "gross", "deductions", "employer", "issue"]


class Register(forms.Form):
    start = forms.DateField(widget=forms.DateInput(attrs={"type": "date"}))
    end = forms.DateField(widget=forms.DateInput(attrs={"type": "date"}))
    person = forms.ModelChoiceField(Member.objects.none(), required=False)
    department = forms.CharField(required=False)
    status = forms.ChoiceField(
        required=False,
        choices=[("", "All")]
        + choices(
            [
                "Present",
                "Late",
                "Absent",
                "Missing punch",
                "On leave",
                "Holiday",
                "Half-day",
                "Not started",
            ]
        ),
    )

    def clean(self):
        data = super().clean()
        if (
            data.get("start")
            and data.get("end")
            and not 0 <= (data["end"] - data["start"]).days < 62
        ):
            raise forms.ValidationError("Choose up to 62 consecutive days.")
        return data


def attendance(r, me):
    team = people(me)
    today = localdate()
    form = Register(r.GET if "start" in r.GET else {"start": today, "end": today})
    form.fields["person"].queryset = team
    rows = []
    if form.is_valid():
        d = form.cleaned_data
        if d["person"]:
            team = team.filter(pk=d["person"].pk)
        if d["department"]:
            team = team.filter(department__iexact=d["department"])
        dates = (d["start"], d["end"])
        holidays = set(
            Holiday.objects.filter(org=me.org, day__range=dates).values_list(
                "day", flat=True
            )
        )
        punches = {
            (p.person_id, p.day): p
            for p in Punch.objects.filter(person__in=team, day__range=dates)
        }
        overrides = {
            (p.person_id, p.day): p
            for p in DayRecord.objects.filter(person__in=team, day__range=dates)
        }
        leave = list(
            Leave.objects.filter(
                person__in=team,
                state="Approved",
                start__lte=d["end"],
                end__gte=d["start"],
            )
        )
        for person in team:
            day = d["end"]
            while day >= d["start"]:
                p = punches.get((person.pk, day))
                fix = overrides.get((person.pk, day))
                if fix:
                    status = fix.status
                elif p:
                    if day < today and not p.departure:
                        status = "Missing punch"
                    elif (
                        me.org.late_after
                        and localtime(p.arrival).time() > me.org.late_after
                    ):
                        status = "Late"
                    else:
                        status = "Present"
                elif day in holidays:
                    status = "Holiday"
                elif any(
                    x.person_id == person.pk and x.start <= day <= x.end for x in leave
                ):
                    status = "On leave"
                else:
                    status = "Absent" if day < today else "Not started"
                if (
                    (not person.joined or day >= person.joined)
                    and (not d["status"] or d["status"] == status)
                    and (not r.GET.get("open") or p and not p.departure)
                ):
                    rows.append((person, day, status, p, fix))
                day -= timedelta(days=1)
    return dict(filters=form, records=rows)


class LibraryForm(forms.ModelForm):
    dataset = forms.ChoiceField(choices=choices(["Directory", "Leave", "Attendance"]))

    class Meta:
        model = Report
        fields = ["dataset", "department", "daily"]


def report_data(me, report):
    require(me.role in HR and me.org.export_enabled and report.owner_id == me.pk)
    rows = staff(me)
    if report.department:
        rows = rows.filter(department=report.department)
    if report.dataset == "Directory":
        data = rows.values(
            "user__first_name", "user__last_name", "department", "location"
        )
    elif report.dataset == "Leave":
        data = Leave.objects.filter(person__in=rows).values(
            "person_id", "start", "end", "state"
        )
    else:
        data = Punch.objects.filter(person__in=rows).values(
            "person_id", "day", "arrival", "departure"
        )
    log(me, "Exported " + report.dataset)
    return [{k: str(v) if v is not None else "" for k, v in x.items()} for x in data]


@transaction.atomic
def execute(report_id, user_id, org_id):
    me = identity(user_id, org_id)
    report = get(Report.objects.select_for_update(), owner=me, pk=report_id, daily=True)
    require(me.role in HR and me.org.export_enabled)
    if report.last == localdate():
        return
    Snapshot.objects.create(report=report, data=report_data(me, report))
    report.last = localdate()
    report.save()


def dispatch(r, me, area, key):
    org = me.org
    post = r.method == "POST"
    hr = me.role in HR
    owner = me.role == "Owner"
    if area == "bulk":
        require(hr)
        choices = staff(me).order_by("pk")
        if post:
            ids = set(r.POST.getlist("member"))
            department = r.POST.get("department", "").strip()
            selected = list(choices.select_for_update().filter(pk__in=ids))
            require(
                len(ids) == len(selected) and selected and 0 < len(department) <= 70
            )
            snapshot = [
                me.pk,
                org.pk,
                department,
                [[x.pk, x.department] for x in selected],
            ]
            if r.POST.get("confirm"):
                require(r.session.pop("bulk", None) == snapshot)
                for row in selected:
                    log(me, f"Moved #{row.pk} from {row.department} to {department}")
                    row.department = department
                    row.save(update_fields=["department"])
                messages.success(r, f"Updated {len(selected)} employees.")
                return redirect("/people/")
            r.session["bulk"] = snapshot
            return dict(
                changes=selected,
                department=department,
                title="Confirm department changes",
            )
        return dict(options=choices, title="Move employees")
    if area == "hiring":
        return hiring(r, me, key)
    if area == "file":
        doc = get(Document, pk=key, owner__org=org)
        if doc.person_id:
            require(doc.person.org_id == org.pk and (hr or doc.person_id == me.pk))
        else:
            require(
                Applicant.objects.filter(
                    pk=doc.candidate_id, job__in=jobs_for(me)
                ).exists()
            )
        log(me, f"Downloaded document #{key}")
        return HttpResponse(
            bytes(doc.data),
            content_type="application/octet-stream",
            headers={"Content-Disposition": 'attachment; filename="document.pdf"'},
        )
    if area == "upload":
        require(post)
        person = get(people(me), pk=key)
        require(hr or person == me)
        save_doc(r, me, person=person)
        return redirect(f"/people/{key}/")
    if area == "edit":
        require(hr)
        person = get(staff(me), pk=key)
        require(owner or person.role not in HR)
        form = JobDetails(r.POST or None, instance=person)
        form.fields["manager"].queryset = (
            staff(me).filter(role__in=["Manager", "Owner", "HR Admin"]).exclude(pk=key)
        )
        if not owner or person == me:
            form.fields.pop("role")
        if not owner:
            form.fields.pop("recruiting")
        if post and form.is_valid():
            if "role" in form.changed_data and r.POST.get("confirm") != str(person):
                form.add_error("role", "Type the employee name to change access.")
            else:
                form.save()
                log(me, f"Updated member #{key} · {person.role}")
                return redirect(f"/people/{key}/")
        return dict(title="Job and access · " + str(person), form=form, person=person)
    if area == "correct":
        require(post and (hr or me.role == "Manager") and key != me.pk)
        person = get(people(me), pk=key)
        reason = r.POST.get("reason", "").strip()
        date = forms.DateField().clean(r.POST.get("day"))
        status = r.POST.get("status")
        require(
            date <= localdate()
            and reason
            and status in ("Present", "Half-day", "Absent", "On leave")
        )
        DayRecord.objects.update_or_create(
            person=person, day=date, defaults={"reason": reason, "status": status}
        )
        log(me, f"Resolved #{key} on {date} as {status} · {reason[:100]}")
        return redirect("/time/?start=" + str(date) + "&end=" + str(date))
    if area == "create":
        require(me.role in PAY)
        form = Period(r.POST or None)
        if post and form.is_valid():
            run, created = Run.objects.get_or_create(org=org, **form.cleaned_data)
            if created:
                log(me, "Started " + run.period)
            return redirect(
                f"/prepare/{run.pk}/" if not run.final else f"/payroll/{run.pk}/"
            )
        return dict(title="Choose pay period", form=form)
    if area == "prepare":
        require(me.role in PAY)
        run = get(Run.objects.select_for_update(), org=org, pk=key, final=False)
        lines = Line.objects.filter(run=run, person__org=org)
        form = PayForm(
            r.POST or None,
            instance=get(lines, pk=r.GET["line"]) if r.GET.get("line") else None,
        )
        form.fields["person"].queryset = staff(me)
        if form.instance.pk:
            form.fields["person"].disabled = True
        if post and form.is_valid():
            row = form.save(commit=False)
            if lines.filter(person=row.person).exclude(pk=row.pk).exists():
                form.add_error("person", "Already included. Select the existing row.")
            else:
                if row.breakdown and set(form.changed_data).intersection(
                    {"gross", "deductions", "employer"}
                ):
                    form.add_error(
                        None, "Use the India components form to change itemized pay."
                    )
                    return dict(
                        title="Prepare " + run.period, form=form, lines=lines, run=run
                    )
                row.run = run
                row.save()
                log(me, f"Updated pay line #{row.pk} for " + run.period)
                return redirect(r.path)
        return dict(title="Prepare " + run.period, form=form, lines=lines, run=run)
    if area == "reports":
        require(hr)
        reports = Report.objects.filter(owner=me)
        form = LibraryForm(r.POST if post and not key else None)
        if post:
            require(org.export_enabled)
            if key:
                report = get(reports, pk=key)
                if r.POST.get("stop"):
                    report.daily = False
                    report.save()
                    log(me, f"Stopped schedule #{key}")
                    return redirect("/reports/")
                if r.POST.get("snapshot"):
                    data = get(Snapshot, report=report, pk=r.POST["snapshot"]).data
                    log(me, f"Retrieved saved export #{key}")
                else:
                    data = report_data(me, report)
                return JsonResponse(
                    data,
                    safe=False,
                    headers={
                        "Content-Disposition": 'attachment; filename="report.json"'
                    },
                )
            if form.is_valid():
                Report.objects.create(owner=me, **form.cleaned_data)
                log(me, "Saved report")
                return redirect("/reports/")
        return dict(form=form, reports=reports)
    if area == "rules":
        require(hr)
        holiday = Festival(r.POST if "add" in r.POST else None)
        form = Rules(r.POST if "policy" in r.POST else None, instance=org)
        if post and "add" in r.POST and holiday.is_valid():
            if Holiday.objects.filter(
                org=org, day=holiday.cleaned_data["day"]
            ).exists():
                holiday.add_error("day", "Holiday already exists.")
            else:
                Holiday.objects.create(org=org, **holiday.cleaned_data)
                log(me, "Added holiday")
                return redirect(r.path)
        if post and "policy" in r.POST and form.is_valid():
            require(
                r.POST.get("confirm") == org.name and form.cleaned_data["retention"] > 0
            )
            form.save()
            log(me, "Updated policies")
            return redirect(r.path)
        return dict(
            title="Leave, attendance and retention",
            form=form,
            holiday=holiday,
            headcount=staff(me).count(),
        )
    if area == "audit":
        require(hr)
        return dict(
            title="Audit history",
            events=Event.objects.filter(actor__org=org).order_by("-created")[:250],
        )
    raise Http404
