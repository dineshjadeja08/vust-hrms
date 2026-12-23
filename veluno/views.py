import json
import os
import requests
from . import registers
from . import operations, india, business
from .models import Notice
from . import dashboard
from .workflows import dispatch, attendance
from .models import Holiday, Document, Applicant, SecondFactor, Authenticator
from .policy import jobs_for, allowance, notify
from .access import challenge
from datetime import timedelta
from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.forms import UserCreationForm
from django.contrib.auth.decorators import login_required
from django.core import signing
from django.core.mail import send_mail
from django.template.loader import render_to_string
from django.core.validators import validate_email
from django.core.exceptions import ValidationError
from django.http import Http404, HttpResponse, JsonResponse
from django.shortcuts import render, redirect, get_object_or_404
from django.utils import timezone as tz
from django.views.decorators.cache import never_cache
from django.db.models import Q
from .models import Organization, Member, Leave, Run, Line, Punch, Invite, Event
from .policy import (
    HR,
    PAY,
    identity,
    people,
    require,
    slips,
    log,
    export_job,
    transaction,
)
from .forms import Signup, Setup, Request


@transaction.atomic
def signup(r):
    token = r.GET.get("invite")
    invite = None
    if token:
        try:
            pk = signing.loads(token, salt="invite", max_age=604800)
        except signing.BadSignature:
            raise Http404
        invite = get_object_or_404(
            Invite.objects.select_for_update(),
            pk=pk,
            accepted=False,
            org__state__in=["trial", "active"],
        )
    form = (UserCreationForm if invite else Signup)(r.POST or None)
    if r.method == "POST" and form.is_valid():
        if invite:
            org = Organization.objects.select_for_update().get(pk=invite.org_id)
            require(
                org.state in ("active", "trial")
                and (not org.expires or org.expires >= tz.localdate())
            )
            if invite.target_id:
                target = get_object_or_404(
                    Member.objects.select_for_update(),
                    pk=invite.target_id,
                    org=org,
                    user__is_active=False,
                    user__email__iexact=invite.email,
                    role="Employee",
                    source_employee__startswith="xlsx-",
                    status="Active",
                )
            else:
                require(
                    org.member_set.count() < org.seats
                    and not org.member_set.filter(
                        user__email__iexact=invite.email
                    ).exists()
                )
            invite.accepted = True
            invite.save()
        else:
            org = Organization.objects.create(
                name=form.cleaned_data["company"],
                created=tz.localdate(),
                seats=20,
                expires=tz.localdate() + timedelta(days=14),
                export_enabled=True,
            )
        user = form.save(commit=False)
        user.email = invite.email if invite else form.cleaned_data["email"]
        if invite and invite.target_id:
            user.first_name = target.user.first_name
            user.last_name = target.user.last_name
            user.save()
            target.user = user
            target.save(update_fields=["user"])
            me = target
        else:
            user.save()
            me = Member.objects.create(
                org=org, user=user, role="Employee" if invite else "Owner"
            )
        log(me, "Joined organization")
        login(r, user)
        r.session["org"] = org.pk
        return redirect("/" if invite else "/settings/")
    return render(
        r,
        "login.html",
        dict(
            form=form, title=f"Join {invite.org}" if invite else "Create your workspace"
        ),
    )


@never_cache
@login_required
@transaction.atomic
def workspace(r, area="home", key=None):
    memberships = Member.objects.filter(user=r.user, status="Active").select_related(
        "org"
    )
    post = r.method == "POST"
    if area == "switch":
        require(post)
        choice = get_object_or_404(memberships, pk=r.POST.get("membership"))
        r.session["org"] = choice.org_id
        return redirect("/")
    selected = (
        memberships.filter(org_id=r.session["org"]).first()
        if r.session.get("org")
        else memberships.first()
    )
    if (
        not selected
        or (selected.org.expires and selected.org.expires < tz.localdate())
        or selected.org.state not in ("active", "trial")
    ):
        return render(r, "blocked.html", locals(), status=403)
    me = identity(r.user.pk, selected.org_id)
    org = me.org
    if post and "workspace_id" in r.POST:
        require(r.POST["workspace_id"] == str(org.pk))
    if r.session.get("org") != org.pk:
        r.session["org"] = org.pk
    hr = me.role in HR
    pay = me.role in PAY
    lead = hr or me.role == "Manager"
    nav = ["Home", "People", "Time", "Leave", "Payroll"] + (
        ["Hiring", "Reports", "Settings"] if hr else []
    )
    today = tz.localdate()
    jobs = jobs_for(me)
    if not hr and (jobs.exists() or me.recruiting == "Recruiter"):
        nav.append("Hiring")
    holidays = Holiday.objects.filter(org=org, day__gte=today).order_by("day")
    entitlement = allowance(me, today)
    team = people(me)
    own = Leave.objects.filter(person=me)
    queue = Leave.objects.filter(person__in=team.exclude(pk=me.pk)) if lead else own
    pending = queue.filter(state="Pending", end__gte=today)
    if org.manager_first and lead:
        pending = pending.filter(Q(person__manager=me) | Q(person__manager=None))
    if area == "cancel":
        require(post)
        request = get_object_or_404(own.select_for_update(), pk=key, state="Pending")
        request.state = "Cancelled"
        request.save()
        log(me, f"Cancelled leave #{key}")
        return redirect("/leave/")
    if area == "enroll":
        require(post and me.user.email)
        return challenge(r, r.user, True)
    balance = entitlement - sum(
        x.days
        for x in own.filter(start__year=today.year, state__in=["Approved", "Pending"])
    )
    documents = slips(me).order_by("-run__period")
    runs = (
        Run.objects.filter(org=org).order_by("-period") if pay else Run.objects.none()
    )
    punch = Punch.objects.filter(person=me, day=today).first()
    title = area.capitalize()
    menu, active_nav = dashboard.navigation(locals())
    common = [
        ("calendar-clock", "Shifts", "shifts"),
        ("wallet", "Expenses", "expenses"),
        ("trending-up", "Goals & Reviews", "goals"),
        ("users", "Org Chart", "structure"),
        ("calendar-days", "Leave Calendar", "calendar"),
    ]
    if lead:
        common.append(("chart-pie", "Analytics", "analytics"))
    if hr:
        common.append(("user-round-plus", "Import People", "imports"))
    menu.append(
        (
            "Team tools",
            [(icon, label, f"/{slug}/", slug) for icon, label, slug in common],
        )
    )
    menu.append(
        (
            "Help & account",
            [
                ("circle-help", "HR Assistant", "/assistant/", "assistant"),
                ("bell", "Notifications", "/notices/", "notices"),
                ("settings", "Preferences", "/preferences/", "preferences"),
                ("file-text", "Support", "/support/", "support"),
            ],
        )
    )
    unread = Notice.objects.filter(person=me, seen=False).count()
    extra = {}
    if area == "home":
        title = (
            "Executive Overview" if hr else "Team Overview" if lead else "My Workday"
        )
        if lead:
            extra = dashboard.overview(locals())
    elif area == "teams":
        require(lead)
        groups = dashboard.departments(list(dashboard.roster(team, today)))
    elif area == "search":
        extra = dashboard.search(locals())
    elif area == "people":
        if key:
            person = get_object_or_404(team, pk=key)
            title = str(person)
            history = Leave.objects.filter(person=person).order_by("-start")
            punches = Punch.objects.filter(person=person).order_by("-day")[:10]
            events = (
                Event.objects.filter(actor=person).order_by("-created")[:10]
                if hr or person == me
                else []
            )
            files = (
                Document.objects.filter(owner__org=org, person=person)
                if hr or person == me
                else []
            )
            enrolled = SecondFactor.objects.filter(user=me.user).exists()
            area = "profile"
        else:
            title = "Contractors" if active_nav == "contractors" else "People Directory"
            query = r.GET.get("q", "").strip()
            rows = team.filter(joined__gt=today) if r.GET.get("upcoming") else team
            if r.GET.get("current"):
                rows = dashboard.roster(rows, today)
            if r.GET.get("unassigned"):
                rows = rows.filter(department="")
            for word in query.split()[:6]:
                rows = rows.filter(
                    Q(user__first_name__icontains=word)
                    | Q(user__last_name__icontains=word)
                    | Q(title__icontains=word)
                    | Q(user__username__icontains=word)
                )
            filters = []
            for field in ["department", "location", "employment", "status", "title"]:
                chosen = r.GET.get(field)
                filters.append(
                    (
                        field,
                        team.exclude(**{field: ""})
                        .values_list(field, flat=True)
                        .distinct(),
                        chosen,
                    )
                )
                if chosen:
                    rows = rows.filter(**{field: chosen})
            extra = registers.directory(r, me, team, rows)
            if not isinstance(extra, dict):
                return extra
    elif area == "time":
        if post:
            Member.objects.select_for_update().get(pk=me.pk, org=org)
            now = tz.now()
            if r.POST.get("action") == "start":
                Punch.objects.get_or_create(
                    person=me,
                    day=today,
                    defaults={
                        "arrival": now,
                        "coordinates": operations.location(r.POST),
                    },
                )
            elif r.POST.get("action") == "stop":
                Punch.objects.filter(person=me, day=today, departure=None).update(
                    departure=now
                )
            return redirect("/time/")
        register = Punch.objects.filter(person__in=team).order_by("-day")
        if r.GET.get("open"):
            register = register.filter(day=today, departure=None)
        if punch:
            minutes = int(
                ((punch.departure or tz.now()) - punch.arrival).total_seconds() / 60
            )
            elapsed = f"{minutes//60} h {minutes%60} min"
    elif area == "leave":
        if key:
            require(post and lead)
            item = get_object_or_404(pending.select_for_update(), pk=key)
            state = r.POST.get("state")
            require(state in ["Approved", "Rejected"])
            item.state = state
            item.save()
            notify(
                item.person,
                "Leave decision",
                f"Your leave request was {state.lower()}.",
            )
            log(me, f"{state} leave #{key}")
            messages.success(r, "Decision saved.")
            return redirect("/leave/")
        form = Request(r.POST or None, org=org)
        if post and form.is_valid():
            Member.objects.select_for_update().get(org=org, pk=me.pk)
            item = form.save(commit=False)
            item.category = form.cleaned_data.get("category") or "Annual"
            a, b = item.start, item.end
            active = own.filter(state__in=["Pending", "Approved"])
            remaining = entitlement - sum(
                x.days for x in active.filter(start__year=today.year)
            )
            if a < today or b.year != today.year:
                form.add_error(
                    None, "Choose dates from today through 31 December this year."
                )
            elif item.days > remaining:
                form.add_error(None, "This request exceeds your available days.")
            elif active.filter(start__lte=b, end__gte=a).exists():
                form.add_error(None, "You already have a request for these dates.")
            else:
                item.person = me
                item.save()
                for recipient in (
                    Member.objects.filter(org=org, status="Active")
                    .filter(Q(pk=me.manager_id) | Q(role__in=HR))
                    .exclude(pk=me.pk)
                ):
                    if (
                        not org.manager_first
                        or not me.manager_id
                        or recipient.pk == me.manager_id
                    ):
                        notify(
                            recipient,
                            "Leave request",
                            "A request is waiting for review.",
                        )
                log(me, f"Requested leave #{item.pk}")
                messages.success(r, "Leave submitted for approval.")
                return redirect("/leave/")
        approvals = list(pending) if lead else []
        for item in approvals:
            item.conflict = queue.filter(
                state="Approved", start__lte=item.end, end__gte=item.start
            ).exists()
        calendar = queue.filter(state="Approved", end__gte=today).order_by("start")
    elif area == "payroll":
        title = "My Payslips" if active_nav == "slips" else "Payroll Runs"
        if key:
            require(pay)
            run = get_object_or_404(runs.select_for_update(), pk=key)
            title = "Pay review · " + run.period
            lines = list(
                Line.objects.filter(run=run, person__org=org).select_related(
                    "person__user", "run"
                )
            )
            issues = [x for x in lines if x.problem]
            missing = Member.objects.filter(org=org, status="Active").exclude(
                pk__in=[x.person_id for x in lines]
            )
            blocked = (
                not lines
                or issues
                or missing.exists()
                or len(lines) != run.line_set.count()
            )
            totals = [
                (f.capitalize(), sum(getattr(x, f) for x in lines))
                for f in ["gross", "deductions", "employer", "net"]
            ]
            snapshot = signing.Signer(salt="review").signature(
                str(
                    (
                        me.pk,
                        org.pk,
                        run.pk,
                        run.period,
                        sorted(
                            (
                                x.pk,
                                x.person_id,
                                str(x.gross),
                                str(x.deductions),
                                str(x.employer),
                                x.issue,
                                str(x.breakdown),
                            )
                            for x in lines
                        ),
                    )
                )
            )
            if not post and not blocked:
                r.session[f"review-{run.pk}"] = snapshot
            if post:
                require(
                    r.session.get(f"review-{run.pk}") == snapshot
                    and not run.final
                    and not blocked
                    and r.POST.get("confirm") == run.period
                )
                require(runs.filter(pk=key, final=False).update(final=True) == 1)
                for line in lines:
                    line.snapshot = {"name": str(line.person), "org": str(org)}
                    line.save(update_fields=["snapshot"])
                    notify(
                        line.person,
                        "Payslip available",
                        f"Your {run.period} payslip is ready in Payroll.",
                    )
                log(me, "Finalized " + run.period)
                messages.success(r, "Finalized. Payslips are now available.")
                return redirect(r.path)
            if not run.final:
                log(me, "Opened review " + run.period)
            audit = Event.objects.filter(
                actor__org=org, action__endswith=run.period
            ).order_by("-created")
            extra = registers.ledger(r, me, run, lines, missing)
            if not isinstance(extra, dict):
                return extra
            area = "review"
        elif r.GET.get("open"):
            runs = runs.filter(final=False)
    elif area == "slip":
        line = get_object_or_404(slips(me), pk=key)
        log(me, f"Downloaded payslip #{key}")
        return india.pdf(line)
    elif area == "export":
        require(post)
        return JsonResponse(
            export_job(me.user_id, org.pk),
            safe=False,
            headers={"Content-Disposition": 'attachment; filename="people.json"'},
        )
    elif area == "settings":
        require(hr)
        form = Setup(
            r.POST or None, instance=org, initial={"department": me.department}
        )
        count = team.count()
        has_2fa = Authenticator.objects.filter(user=me.user).exists()
        if post and "enable_2fa" in r.POST:
            r.session["enroll_2fa"] = me.user.pk
            r.session.pop("mfa_user", None)
            return redirect("/authenticator/")
        if post and "disable_2fa" in r.POST:
            Authenticator.objects.filter(user=me.user).delete()
            r.session["mfa_user"] = me.user.pk
            log(me, "Disabled two-factor authentication")
            messages.success(r, "Two-factor authentication disabled.")
            return redirect("/settings/")
        if post and "invite" in r.POST:
            email = r.POST["invite"]
            try:
                validate_email(email)
            except ValidationError:
                messages.error(r, "Enter a valid email address.")
            else:
                target = team.filter(
                    user__email__iexact=email,
                    user__is_active=False,
                    source_employee__startswith="xlsx-",
                    role="Employee",
                    status="Active",
                ).first()
                if not target and team.filter(user__email__iexact=email).exists():
                    messages.error(
                        r, "That email already belongs to this organization."
                    )
                    return redirect("/settings/")
                require(target or count < org.seats)
                invite = Invite.objects.create(org=org, email=email, target=target)
                url = r.build_absolute_uri(
                    "/signup/?invite=" + signing.dumps(invite.pk, salt="invite")
                )
                html = render_to_string(
                    "email.html",
                    {
                        "heading": "Join " + org.name,
                        "body": "You have been invited to join your team's workspace on Veluno HRMS.",
                        "cta_url": url,
                        "cta_label": "Accept invitation",
                        "note": "This invitation link expires in seven days.",
                    },
                )
                send_mail(
                    "Join " + org.name,
                    "Create your account within seven days. " + url,
                    None,
                    [email],
                    html_message=html,
                )
                log(me, "Created employee invitation")
                messages.success(r, "Invitation created.")
                return redirect("/settings/")
        elif post and form.is_valid():
            if r.POST.get("apply") and r.session.pop("preview", None) == [
                org.pk,
                count,
                form.cleaned_data,
            ]:
                form.instance.save(update_fields=["name", "cycle", "allowance"])
                me.department = form.cleaned_data["department"]
                me.save()
                log(me, "Updated organization settings")
                return redirect("/settings/")
            r.session["preview"] = [org.pk, count, form.cleaned_data]
            preview = True
    else:
        if area in (
            "onboarding",
            "feed",
            "photo",
            "notices",
            "preferences",
            "expenses",
            "goals",
            "shifts",
            "support",
            "structure",
            "calendar",
            "imports",
            "components",
            "assistant",
            "analytics",
        ):
            result = operations.extras(r, me, area, key)
            if isinstance(result, dict):
                return render(r, "tools.html", {**locals(), **result})
        else:
            result = dispatch(r, me, area, key)
        if not isinstance(result, dict):
            return result
        return render(r, area + ".html", {**locals(), **result})
    context = {**locals(), **extra}
    if area == "time":
        context.update(attendance(r, me))
    return render(r, area + ".html", context)


@login_required
def ai_chat(r):
    from django.core.cache import cache

    if r.method != "POST":
        return JsonResponse({"error": "POST required"}, status=405)
    rate_key = f"ai_chat:{r.user.pk}"
    hits = cache.get(rate_key, 0)
    if hits >= 20:
        return JsonResponse(
            {"error": "Too many requests. Please wait a minute before asking again."},
            status=429,
        )
    cache.set(rate_key, hits + 1, 60)
    try:
        payload = json.loads(r.body or "{}")
    except ValueError:
        return JsonResponse({"error": "Invalid JSON"}, status=400)
    message = (payload.get("message") or "").strip()
    if not message:
        return JsonResponse({"error": "Message is required"}, status=400)
    memberships = Member.objects.filter(user=r.user).select_related("org")
    selected = (
        memberships.filter(org_id=r.session["org"]).first()
        if r.session.get("org")
        else memberships.first()
    )
    if not selected:
        return JsonResponse({"error": "No active workspace"}, status=403)
    me = identity(r.user.pk, selected.org_id)
    org = me.org
    today = tz.localdate()
    balance = allowance(me, today)
    punch = Punch.objects.filter(person=me, day=today).first()
    punch_state = (
        "clocked out"
        if punch and punch.departure
        else ("clocked in" if punch else "not clocked in")
    )
    holidays = ", ".join(
        f"{h.day}: {h.name}"
        for h in Holiday.objects.filter(org=org, day__gte=today).order_by("day")[:4]
    ) or "none scheduled"
    scope_note = ""
    if me.role in HR or me.role == "Manager":
        scoped_people = people(me)
        pending_count = Leave.objects.filter(
            person__in=scoped_people, state="Pending"
        ).count()
        scope_note = (
            f" Team size in scope: {scoped_people.count()}."
            f" Pending leave approvals: {pending_count}."
        )
    system_prompt = (
        f"You are Veluno AI, a concise enterprise HRMS assistant for {org.name}. "
        f"Current user: {me} (role: {me.role}). Today: {today}. "
        f"User leave balance: {balance} days. Today's attendance: {punch_state}. "
        f"Upcoming holidays: {holidays}.{scope_note} "
        "Be brief, accurate, and direct users to /leave/, /time/, /payroll/, /people/, "
        "/hiring/, or /reports/ when relevant. Never invent salary or private records."
    )
    api_key = os.environ.get("GROQ_API_KEY", "").strip()
    if not api_key:
        return JsonResponse(
            {
                "configured": False,
                "reply": "Groq AI is ready, but GROQ_API_KEY is not set on the server yet. Set GROQ_API_KEY in your environment and restart the server.",
            }
        )
    messages_list = [{"role": "system", "content": system_prompt}]
    for item in (payload.get("history") or [])[-6:]:
        role = item.get("role")
        content = (item.get("content") or "").strip()
        if role in ("user", "assistant") and content:
            messages_list.append({"role": role, "content": content[:1000]})
    messages_list.append({"role": "user", "content": message[:1500]})
    try:
        res = requests.post(
            "https://api.groq.com/openai/v1/chat/completions",
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            },
            json={
                "model": os.environ.get("GROQ_MODEL", "openai/gpt-oss-20b"),
                "messages": messages_list,
                "temperature": 0.3,
                "max_tokens": 512,
            },
            timeout=15,
        )
        res.raise_for_status()
        reply = res.json()["choices"][0]["message"]["content"].strip()
        return JsonResponse({"configured": True, "reply": reply})
    except requests.RequestException as exc:
        return JsonResponse(
            {"error": f"Groq request failed: {exc}"}, status=502
        )


@never_cache
def home(r):
    if not r.user.is_authenticated and r.session.get("check"):
        return redirect("/verify/")
    if not r.user.is_authenticated:
        return business.landing(r)
    return workspace(r)
