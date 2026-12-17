import os, json, math, zipfile
from datetime import datetime, timedelta, date
from io import BytesIO
from uuid import uuid4
import requests
from django import forms
from django.core.validators import validate_email
from django.core.exceptions import ValidationError
from django.core import signing
from django.core.mail import send_mail
from django.contrib import messages
from django.contrib.auth.models import User
from django.http import HttpResponse, JsonResponse, Http404
from django.db import transaction
from django.shortcuts import get_object_or_404 as get, redirect
from django.utils import timezone as tz
from django.db.models import Sum, Count
from .models import (
    Organization,
    Member,
    Leave,
    Notice,
    Shift,
    Expense,
    Goal,
    Ticket,
    Line,
    Run,
    Punch,
    Invite,
    Applicant,
)
from .policy import require, log, notify, people, HR, PAY, jobs_for
from .india import Components
from .workflows import staff


class ExpenseForm(forms.ModelForm):
    class Meta:
        model = Expense
        fields = ["purpose", "amount", "day"]
        widgets = {"day": forms.DateInput(attrs={"type": "date"})}

    def clean_amount(self):
        value = self.cleaned_data["amount"]
        if value <= 0:
            raise forms.ValidationError("Enter a positive amount.")
        return value


class GoalForm(forms.ModelForm):
    class Meta:
        model = Goal
        fields = ["objective", "result", "due"]
        widgets = {"due": forms.DateInput(attrs={"type": "date"})}


class ShiftForm(forms.ModelForm):
    person = forms.ModelChoiceField(Member.objects.none())

    class Meta:
        model = Shift
        fields = ["person", "day", "start", "end"]
        widgets = {
            "day": forms.DateInput(attrs={"type": "date"}),
            "start": forms.TimeInput(attrs={"type": "time"}),
            "end": forms.TimeInput(attrs={"type": "time"}),
        }

    def clean(self):
        d = super().clean()
        if d.get("start") and d.get("end") and d["end"] <= d["start"]:
            raise forms.ValidationError("End must be later on the same day.")
        return d


class SupportForm(forms.ModelForm):
    class Meta:
        model = Ticket
        fields = ["subject", "body"]


class Prefs(forms.Form):
    dark = forms.BooleanField(required=False, label="Dark mode")
    order = forms.ChoiceField(
        choices=[
            ("metrics", "Metrics first"),
            ("tasks", "Tasks first"),
            ("reverse", "Reverse metric order"),
        ]
    )
    phone = forms.RegexField(
        r"^\+[1-9]\d{7,14}$", required=False, label="WhatsApp number with country code"
    )
    consent = forms.BooleanField(
        required=False, label="I agree to receive WhatsApp notifications at my number"
    )
    photo = forms.ImageField(required=False)
    remove_photo = forms.BooleanField(
        required=False, label="Remove current profile photo"
    )

    def clean(self):
        d = super().clean()
        if d.get("consent") and not d.get("phone"):
            self.add_error("phone", "Enter your own number.")
        return d


def location(data):
    if not data.get("latitude"):
        return {}
    try:
        lat, lon, accuracy = [
            float(data[k]) for k in ["latitude", "longitude", "accuracy"]
        ]
    except (KeyError, TypeError, ValueError):
        return {}
    if not (-90 <= lat <= 90 and -180 <= lon <= 180 and 0 <= accuracy <= 10000):
        return {}
    return dict(
        latitude=round(lat, 4), longitude=round(lon, 4), accuracy=round(accuracy)
    )


def roster_file(upload):
    from openpyxl import load_workbook

    if not upload or upload.size > 2000000:
        raise ValueError()
    with zipfile.ZipFile(upload) as archive:
        if sum(z.file_size for z in archive.infolist()) > 15000000:
            raise ValueError()
    upload.seek(0)
    book = load_workbook(upload, read_only=True, keep_links=False)
    try:
        rows = book.active.iter_rows(values_only=True, max_col=6, max_row=502)
        if tuple(next(rows)) != (
            "First name",
            "Last name",
            "Email",
            "Department",
            "Title",
            "Location",
        ):
            raise ValueError()
        clean = []
        seen = set()
        for row in rows:
            if not any(row):
                continue
            values = [str(x or "").strip() for x in row]
            if (
                len(clean) >= 500
                or not all(values[:3])
                or any(len(x) > 70 or x.startswith("=") for x in values)
            ):
                raise ValueError()
            validate_email(values[2])
            values[2] = values[2].lower()
            if values[2] in seen:
                raise ValueError()
            seen.add(values[2])
            clean.append(values)
        if not clean or book.active.max_row and book.active.max_row > 501:
            raise ValueError()
        return clean
    finally:
        book.close()


def ask(me, topic):
    topics = {
        "leave": "Explain where to request time off and what reserved days mean.",
        "pay": "Explain where published payslips appear.",
        "time": "Explain clocking in and out and voluntary GPS.",
    }
    require(topic in topics)
    facts = {
        "leave": f"Open Leave. Pending and approved requests reserve calendar days. Annual allowance is {me.org.allowance} days.",
        "pay": "Open My Payslips and choose Download PDF. Only published periods appear.",
        "time": "Open Attendance. Location is optional. Clock in and out once per day.",
    }
    if not os.getenv("OPENAI_API_KEY") or not os.getenv("VELUNO_AI_MODEL"):
        return facts[topic], False
    try:
        resp = requests.post(
            "https://api.openai.com/v1/responses",
            headers={"Authorization": "Bearer " + os.environ["OPENAI_API_KEY"]},
            json={
                "model": os.environ["VELUNO_AI_MODEL"],
                "store": False,
                "input": topics[topic]
                + " Use only these facts in two short sentences. "
                + facts[topic],
            },
            timeout=10,
        )
        resp.raise_for_status()
        return (
            next(
                p["text"]
                for item in resp.json()["output"]
                for p in item.get("content", [])
                if p.get("type") == "output_text"
            ),
            True,
        )
    except (requests.RequestException, ValueError, KeyError, StopIteration):
        return facts[topic], False


def extras(r, me, area, key):
    org = me.org
    team = people(me)
    lead = me.role in HR or me.role == "Manager"
    post = r.method == "POST"
    today = tz.localdate()
    if area == "calendar":
        import calendar

        try:
            start = datetime.strptime(
                r.GET.get("month", today.strftime("%Y-%m")), "%Y-%m"
            ).date()
            require(1900 <= start.year <= 2200)
        except ValueError:
            raise Http404
        weeks = calendar.Calendar().monthdatescalendar(start.year, start.month)
        dates = Leave.objects.filter(
            person__in=team,
            state="Approved",
            start__lte=weeks[-1][-1],
            end__gte=weeks[0][0],
        ).select_related("person__user")
        return dict(
            title="Leave calendar",
            month=start,
            weeks=[
                [
                    (day, [str(x.person) for x in dates if x.start <= day <= x.end])
                    for day in week
                ]
                for week in weeks
            ],
        )
    if area == "notices":
        rows = Notice.objects.filter(person=me).order_by("-created")
        if post:
            rows.update(seen=True)
            return redirect(r.path)
        return dict(rows=rows[:100], title="Notifications")
    if area == "feed":
        return JsonResponse(
            {"count": Notice.objects.filter(person=me, seen=False).count()}
        )
    if area == "photo":
        person = get(team, pk=key)
        if not person.photo:
            raise Http404
        return HttpResponse(bytes(person.photo), content_type="image/jpeg")
    if area == "preferences":
        form = Prefs(
            r.POST if post else None, r.FILES if post else None, initial=me.preferences
        )
        if me.role in HR:
            form.fields["accent"] = forms.ChoiceField(
                choices=[(x, x) for x in ["Indigo", "Teal", "Plum"]],
                initial=org.accent,
                label="Organization accent",
            )
        if post and form.is_valid():
            d = form.cleaned_data.copy()
            photo = d.pop("photo")
            if d.pop("remove_photo") and not photo:
                me.photo = None
            if photo:
                from PIL import Image, ImageOps

                require(photo.size <= 3000000)
                image = Image.open(photo)
                require(image.width * image.height <= 16000000)
                stream = BytesIO()
                ImageOps.fit(
                    ImageOps.exif_transpose(image).convert("RGB"), (192, 192)
                ).save(stream, "JPEG")
                me.photo = stream.getvalue()
            if "accent" in d:
                org.accent = d.pop("accent")
                org.save(update_fields=["accent"])
            me.preferences = d
            me.save(update_fields=["preferences", "photo"])
            log(me, "Updated preferences")
            messages.success(r, "Preferences saved.")
            return redirect(r.path)
        return dict(form=form, title="Preferences")
    if area == "onboarding":
        if post:
            me.onboarded = True
            me.save(update_fields=["onboarded"])
            log(me, "Completed employee onboarding")
            return redirect("/")
        return dict(title="Welcome to " + org.name)
    if area == "structure":
        return dict(
            title="Reporting lines",
            nodes=[
                (p, [x for x in team if x.manager_id == p.pk])
                for p in team
                if any(x.manager_id == p.pk for x in team)
            ],
            unassigned=[x for x in team if not x.manager_id],
        )
    if area == "support":
        form = SupportForm(r.POST or None)
        if post and form.is_valid():
            Ticket.objects.create(author=me, **form.cleaned_data)
            return redirect(r.path)
        return dict(
            form=form, rows=Ticket.objects.filter(author=me).order_by("-created")
        )
    if area == "expenses":
        form = ExpenseForm(r.POST or None)
        if key:
            require(post and lead)
            item = get(
                Expense.objects.select_for_update(),
                pk=key,
                person__in=team.exclude(pk=me.pk),
                state="Pending",
            )
            require(r.POST.get("state") in ("Approved", "Rejected"))
            item.state = r.POST["state"]
            item.decided_by = me
            item.save()
            notify(item.person, "Expense decision", "Expense " + item.state.lower())
            log(me, f"{item.state} expense #{key}")
            return redirect("/expenses/")
        if post and form.is_valid():
            Expense.objects.create(person=me, **form.cleaned_data)
            log(me, "Submitted expense")
            return redirect(r.path)
        return dict(
            form=form,
            rows=Expense.objects.filter(person__in=team)
            .select_related("person__user")
            .order_by("-day"),
        )
    if area == "goals":
        form = GoalForm(r.POST or None)
        if key:
            require(post)
            item = get(Goal.objects.select_for_update(), pk=key, person__in=team)
            if item.person_id == me.pk:
                val = r.POST.get("progress", "")
                require(val.isdecimal() and 0 <= int(val) <= 100)
                item.progress = int(val)
            else:
                require(lead and r.POST.get("review", "").strip())
                item.review = r.POST["review"][:3000]
                item.reviewer = me
                notify(item.person, "Review", "Your goal received feedback.")
            item.save()
            log(me, f"Updated goal #{key}")
            return redirect("/goals/")
        if post and form.is_valid():
            Goal.objects.create(person=me, **form.cleaned_data)
            return redirect("/goals/")
        return dict(
            title="Goals & reviews",
            form=form,
            rows=Goal.objects.filter(person__in=team)
            .select_related("person__user")
            .order_by("due"),
        )
    if area == "shifts":
        form = ShiftForm(r.POST or None)
        form.fields["person"].queryset = team
        if post:
            require(lead)
            if form.is_valid():
                d = form.cleaned_data.copy()
                person = d.pop("person")
                day = d.pop("day")
                Shift.objects.update_or_create(person=person, day=day, defaults=d)
                log(me, f"Assigned shift #{person.pk} for {day}")
                notify(person, "Shift updated", f"Check your shift for {day}.")
                return redirect(r.path)
        punches = {
            (p.person_id, p.day): p
            for p in Punch.objects.filter(
                person__in=team, day__gte=today - timedelta(days=31)
            )
        }
        rows = (
            Shift.objects.filter(person__in=team, day__gte=today - timedelta(days=31))
            .select_related("person__user")
            .order_by("-day")
        )
        for x in rows:
            p = punches.get((x.person_id, x.day))
            planned = datetime.combine(x.day, x.end) - datetime.combine(x.day, x.start)
            if p and p.departure:
                x.extra = max(
                    0, int((p.departure - p.arrival - planned).total_seconds() / 60)
                )
        return dict(form=form, rows=rows, title="Shifts & overtime")
    if area == "imports":
        require(me.role in HR)
        if r.GET.get("template"):
            from openpyxl import Workbook

            book = Workbook()
            book.active.append(
                ["First name", "Last name", "Email", "Department", "Title", "Location"]
            )
            buf = BytesIO()
            book.save(buf)
            return HttpResponse(
                buf.getvalue(),
                content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                headers={"Content-Disposition": 'attachment; filename="team.xlsx"'},
            )
        if post:
            if "confirm" in r.POST:
                preview = r.session.pop("roster", None)
                require(
                    preview
                    and preview[:2] == [me.pk, org.pk]
                    and r.POST["confirm"] == org.name
                )
                rows = preview[2]
                org = Organization.objects.select_for_update().get(pk=org.pk)
                existing = {
                    x.lower()
                    for x in Member.objects.filter(org=org).values_list(
                        "user__email", flat=True
                    )
                }
                require(
                    not any(row[2] in existing for row in rows)
                    and org.member_set.count() + len(rows) <= org.seats
                )
                for first, last, email, dept, title, city in rows:
                    user = User.objects.create_user(
                        "staff-" + uuid4().hex,
                        email=email,
                        first_name=first,
                        last_name=last,
                        is_active=False,
                    )
                    Member.objects.create(
                        user=user,
                        org=org,
                        role="Employee",
                        department=dept,
                        title=title,
                        location=city,
                        source_employee="xlsx-" + uuid4().hex,
                    )
                log(me, f"Imported {len(rows)} employees")
                return redirect("/people/")
            try:
                rows = roster_file(r.FILES.get("sheet"))
            except (
                ValueError,
                ValidationError,
                TypeError,
                zipfile.BadZipFile,
                KeyError,
                OSError,
                StopIteration,
            ):
                messages.error(
                    r,
                    "Use the Excel template with 1–500 unique rows, valid email and cells up to 70 characters.",
                )
                return redirect(r.path)
            r.session["roster"] = [me.pk, org.pk, rows]
            return dict(rows=rows)
        return {}
    if area == "components":
        require(me.role in PAY)
        row = get(Line, pk=key, run__org=org, person__org=org, run__final=False)
        run = get(Run.objects.select_for_update(), pk=row.run_id, org=org, final=False)
        initial = {"gross": row.gross, **row.breakdown.get("inputs", {})}
        form = Components(r.POST or None, initial=initial)
        if post and form.is_valid():
            row.gross = form.cleaned_data["gross"]
            row.deductions = form.total
            row.employer = sum(form.employer.values())
            row.breakdown = {
                k: {a: str(b) for a, b in values.items() if b is not None}
                for k, values in [
                    ("deductions", form.parts),
                    ("employer", form.employer),
                    ("inputs", form.cleaned_data),
                ]
            }
            row.breakdown["reviewer"] = me.pk
            row.save()
            log(me, f"Calculated components #{key} for " + run.period)
            return redirect(f"/payroll/{run.pk}/")
        return dict(form=form, title="India payroll · " + str(row.person))
    if area == "assistant":
        answer, ai = ask(me, r.POST["topic"]) if post else ("", False)
        return dict(answer=answer, ai=ai, title="HR assistant")
    if area == "analytics":
        require(lead)
        totals = team.values("department").annotate(n=Count("pk")).order_by("-n")
        return dict(
            totals=totals,
            claims=Expense.objects.filter(person__in=team, state="Approved").aggregate(
                n=Sum("amount")
            )["n"]
            or 0,
            leave_stats=Leave.objects.filter(person__in=team)
            .values("state")
            .annotate(n=Count("pk")),
            goal_count=Goal.objects.filter(person__in=team, progress=100).count(),
        )
    raise Http404
