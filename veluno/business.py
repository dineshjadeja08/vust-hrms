import os, json, hmac, hashlib
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from urllib.parse import urlsplit
import requests
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.db import transaction, connection
from django.db.models import Count, Sum, Q
from django.http import HttpResponse, JsonResponse
from django.shortcuts import render, redirect, get_object_or_404 as get
from django.utils.timezone import localdate
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST
from django.views.decorators.cache import never_cache
from .models import Subscription, Payment, Organization, Member, Hook, Activity, Ticket
from .policy import require, log

PLANS = {"Starter": (999, 20), "Growth": (2499, 50), "Professional": (4999, 100)}


def prices():
    return [
        (name, rate, seats, Decimal(rate) * Decimal("9.6"))
        for name, (rate, seats) in PLANS.items()
    ]


def landing(r):
    return render(
        r,
        "landing.html",
        dict(prices=prices(), title="People operations for growing businesses"),
    )


def ready(r):
    with connection.cursor() as cursor:
        cursor.execute("SELECT 1")
    return JsonResponse({"ready": True})


@never_cache
@login_required
@transaction.atomic
def billing(r, org_id):
    member = get(Member, user=r.user, org_id=org_id, role="Owner", status="Active")
    org = Organization.objects.select_for_update().get(pk=org_id)
    subs = Subscription.objects.filter(org=org)
    current = (
        subs.exclude(state__in=["cancelled", "completed", "expired"])
        .order_by("-pk")
        .first()
    )
    if r.method == "POST":
        name = r.POST.get("plan")
        annual = r.POST.get("interval") == "annual"
        require(name in PLANS and not current and not org.suspended_by_operator)
        plan = os.getenv(
            "RAZORPAY_" + name.upper() + ("_ANNUAL" if annual else "_MONTHLY")
        )
        credentials = (os.getenv("RAZORPAY_KEY_ID"), os.getenv("RAZORPAY_KEY_SECRET"))
        if org.member_set.count() > PLANS[name][1]:
            messages.error(r, "Choose a plan with enough seats.")
        elif not all([*credentials, plan, os.getenv("RAZORPAY_WEBHOOK_SECRET")]):
            messages.error(
                r, "Checkout is awaiting billing configuration. Contact support."
            )
        else:
            try:
                resp = requests.post(
                    "https://api.razorpay.com/v1/subscriptions",
                    auth=credentials,
                    json={
                        "plan_id": plan,
                        "total_count": 5 if annual else 60,
                        "quantity": 1,
                        "customer_notify": 1,
                        "notes": {"workspace": str(org.pk)},
                    },
                    timeout=12,
                )
                resp.raise_for_status()
                data = resp.json()
                url = urlsplit(data["short_url"])
                if url.scheme != "https" or url.hostname not in (
                    "rzp.io",
                    "razorpay.com",
                    "rzp.io.in",
                    "rzp.to",
                    "rzp.in",
                ):
                    raise ValueError()
                Subscription.objects.create(
                    org=org,
                    external=data["id"],
                    url=data["short_url"],
                    plan=name,
                    annual=annual,
                )
                log(member, "Requested " + name + " checkout")
                return redirect(data["short_url"])
            except (requests.RequestException, KeyError, ValueError, TypeError):
                messages.error(
                    r,
                    "Checkout could not be confirmed. Ask support to check the provider before retrying.",
                )
    return render(
        r,
        "billing.html",
        dict(
            title="Subscription",
            company=org,
            current=current,
            prices=prices(),
            payments=Payment.objects.filter(subscription__in=subs)
            .select_related("invoice")
            .defer("invoice__document")
            .order_by("-received")[:30],
        ),
    )


@csrf_exempt
@require_POST
@transaction.atomic
def webhook(r):
    secret = os.getenv("RAZORPAY_WEBHOOK_SECRET")
    if not secret:
        return HttpResponse(status=503)
    require(
        hmac.compare_digest(
            hmac.new(secret.encode(), r.body, hashlib.sha256).hexdigest(),
            r.headers.get("X-Razorpay-Signature", ""),
        )
    )
    event = r.headers.get("X-Razorpay-Event-Id")
    if not event or len(event) > 150:
        return HttpResponse(status=400)
    try:
        data = json.loads(r.body)
        kind = data["event"]
        if kind not in [
            "subscription." + s
            for s in (
                "charged",
                "cancelled",
                "halted",
                "completed",
                "expired",
                "paused",
                "resumed",
                "pending",
                "activated",
            )
        ]:
            return HttpResponse(status=204)
        payload = data["payload"]
        entity = payload["subscription"]["entity"]
        timestamp = int(data["created_at"])
        sub = get(Subscription.objects.select_for_update(), external=entity["id"])
        org = Organization.objects.select_for_update().get(pk=sub.org_id)
        if kind == "subscription.charged":
            pay = payload["payment"]["entity"]
            expected = PLANS[sub.plan][0] * (960 if sub.annual else 100)
            require(
                pay["currency"] == "INR"
                and pay["amount"] == expected
                and pay["status"] == "captured"
            )
            end = datetime.fromtimestamp(
                int(entity["current_end"]), timezone.utc
            ).date()
            payment_id = pay["id"]
    except (TypeError, ValueError, KeyError, OverflowError):
        return HttpResponse(status=400)
    if not Hook.objects.get_or_create(event=event)[1]:
        return HttpResponse(status=204)
    if kind == "subscription.charged":
        payment, _ = Payment.objects.get_or_create(
            external=payment_id, defaults={"subscription": sub, "paise": expected}
        )
        require(payment.subscription_id == sub.pk)
    if timestamp < sub.changed or sub.state in ("cancelled", "expired", "completed"):
        return HttpResponse(status=204)
    previous = sub.state
    sub.changed = timestamp
    sub.state = kind.split(".")[1]
    if not Subscription.objects.filter(org=org, pk__gt=sub.pk).exists():
        if kind == "subscription.charged":
            sub.paid_until = max(end, sub.paid_until or end)
            org.plan = sub.plan
            org.seats = PLANS[sub.plan][1]
            org.export_enabled = sub.plan != "Starter"
            org.expires = sub.paid_until
            if not org.suspended_by_operator:
                org.state = "active"
        elif sub.state in ("halted", "paused") and sub.paid_until:
            org.state = "suspended"
        elif (
            sub.state == "resumed" and sub.paid_until and not org.suspended_by_operator
        ):
            org.state = "active"
        org.save()
        if sub.state in ("pending", "halted") and previous != sub.state:
            from .policy import notify

            for owner in Member.objects.filter(
                org=org, role="Owner", status="Active", user__is_active=True
            ):
                notify(
                    owner,
                    "Payment needs attention",
                    "Open Billing to check your subscription and payment method.",
                )
    sub.save()
    return HttpResponse(status=204)


@never_cache
@login_required
@transaction.atomic
def console(r):
    require(r.user.is_active and r.user.is_superuser)
    if r.method == "POST":
        org = get(Organization.objects.select_for_update(), pk=r.POST.get("org"))
        action = r.POST.get("action")
        if action == "reply":
            ticket = get(Ticket, pk=r.POST.get("ticket"), author__org=org)
            ticket.response = r.POST.get("reply", "").strip()[:3000]
            require(ticket.response)
            ticket.closed = True
            ticket.save()
        else:
            require(
                r.POST.get("confirm") == org.name
                and action in ("suspend", "renew", "resume")
            )
            org.suspended_by_operator = action == "suspend"
            org.state = "suspended" if org.suspended_by_operator else "active"
            if action == "renew":
                try:
                    until = datetime.strptime(
                        r.POST.get("until", ""), "%Y-%m-%d"
                    ).date()
                except ValueError:
                    return HttpResponse("Enter a valid renewal date", status=400)
                require(until >= localdate())
                org.expires = until
            org.save()
        Activity.objects.create(operator=r.user, org=org, action=action)
        return redirect("/platform/")
    today = localdate()
    companies = Organization.objects.annotate(used=Count("member")).order_by("name")
    active = companies.filter(state="active").filter(
        Q(expires__isnull=True) | Q(expires__gte=today)
    )
    paid = Subscription.objects.filter(org__in=active, paid_until__gte=today).exclude(
        state__in=["cancelled", "completed", "expired", "halted", "paused"]
    )
    mrr = sum(
        Decimal(PLANS[s.plan][0]) * (Decimal("0.8") if s.annual else 1) for s in paid
    )
    return render(
        r,
        "platform.html",
        dict(
            title="Platform operations",
            companies=companies,
            total=companies.count(),
            active=active.count(),
            mrr=mrr,
            trials=companies.filter(state="trial", expires__gte=today).count(),
            converted=Payment.objects.values("subscription__org").distinct().count(),
            payments=Payment.objects.select_related("subscription__org").order_by(
                "-received"
            )[:50],
            tickets=Ticket.objects.filter(closed=False).select_related("author__org"),
            history=Activity.objects.select_related("operator", "org").order_by(
                "-created"
            )[:30],
        ),
    )


@never_cache
@login_required
def invoice(r, org_id, pk):
    from .models import Invoice

    owner = get(Member, user=r.user, org_id=org_id, role="Owner", status="Active")
    doc = get(Invoice, payment__subscription__org=owner.org, payment_id=pk)
    require(hashlib.sha256(bytes(doc.document)).hexdigest() == doc.checksum)
    log(owner, f"Downloaded invoice #{doc.pk}")
    return HttpResponse(
        bytes(doc.document),
        content_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="invoice-{pk}.pdf"',
            "Content-Security-Policy": "sandbox",
        },
    )
