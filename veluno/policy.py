from django.core.exceptions import PermissionDenied
from .models import Member, Line, Event
from django.db.models import Q
from django.db import transaction

HR = {"Owner", "HR Admin"}
PAY = HR | {"Payroll Admin"}


def require(ok):
    if not ok:
        raise PermissionDenied


def identity(user, org):
    try:
        member = Member.objects.select_related("org", "user").get(
            user_id=user,
            org_id=org,
            status="Active",
            org__state__in=["active", "trial"],
        )
        from django.utils.timezone import localdate

        require(not member.org.expires or member.org.expires >= localdate())
        return member
    except Member.DoesNotExist:
        raise PermissionDenied


def people(me):
    rows = Member.objects.filter(org=me.org).select_related("user")
    if me.role in HR:
        return rows
    if me.role == "Manager":
        return rows.filter(Q(manager=me) | Q(pk=me.pk))
    return rows.filter(pk=me.pk)


def slips(me):
    return Line.objects.filter(
        person=me, run__org=me.org, run__final=True
    ).select_related("run")


def log(me, action):
    Event.objects.create(actor=me, action=action)


@transaction.atomic
def export_job(user_id, org_id):
    me = identity(user_id, org_id)
    require(me.role in HR and me.org.export_enabled)
    data = list(
        people(me).values(
            "user__first_name", "user__last_name", "department", "location"
        )
    )
    log(me, f"Exported {len(data)} people")
    return data


def jobs_for(me):
    from .models import Opening

    rows = Opening.objects.filter(org=me.org)
    if me.role in HR or me.recruiting == "Recruiter":
        return rows
    return rows.filter(Q(manager=me) | Q(interviewer=me))


def allowance(me, today):
    return me.org.allowance * today.month // 12 if me.org.monthly else me.org.allowance


def notify(person, event, body, reminder=None):
    from django.conf import settings

    queued = getattr(settings, "QUEUE_NOTICES", False)
    from django.core.mail import send_mail
    from django.template.loader import render_to_string

    from .models import Notice

    Notice.objects.create(
        recipient=person.user_id,
        workspace=person.org_id,
        reminder=reminder,
        mail_state=(
            "pending"
            if queued and person.user.email and person.user.is_active
            else "off"
        ),
        person=person,
        title=event,
        body=body,
        delivery=(
            "pending"
            if person.preferences.get("consent") and person.preferences.get("phone")
            else "off"
        ),
    )
    if not queued and person.user.email and person.user.is_active:
        address = person.user.email
        text = render_to_string(
            "email.txt", dict(person=person, body=body, org=person.org)
        )
        html = render_to_string(
            "email.html",
            dict(
                heading=event,
                greeting=f"Hello {person},",
                body=body,
                note=f"Sign in to Veluno and select {person.org} to see the details.",
            ),
        )
        transaction.on_commit(
            lambda: send_mail(
                "Veluno · " + event,
                text,
                None,
                [address],
                fail_silently=True,
                html_message=html,
            )
        )
