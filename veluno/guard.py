import time, base64, hashlib
import pyotp
from cryptography.fernet import Fernet
from django.conf import settings
from django.db import transaction
from django.db.models import F
from django.http import HttpResponse
from django.shortcuts import render, redirect
from django.utils.cache import add_never_cache_headers
from django.utils.crypto import salted_hmac
from .models import Member, Window, Authenticator
from .policy import PAY
from .access import Code, challenge


def cipher():
    return Fernet(
        base64.urlsafe_b64encode(
            hashlib.sha256(("veluno.totp." + settings.SECRET_KEY).encode()).digest()
        )
    )


def exceeded(subject, limit):
    now = int(time.time())
    key = salted_hmac(
        "veluno.window", str(now // 600) + ":" + subject, algorithm="sha256"
    ).hexdigest()
    Window.objects.get_or_create(key=key, defaults={"expires": now + 600})
    return not Window.objects.filter(pk=key, count__lt=limit).update(
        count=F("count") + 1
    )


def privileged(user):
    return (
        user.is_superuser
        or user.is_staff
        or Member.objects.filter(user=user, status="Active", role__in=PAY).exists()
    )


class Gate:
    def __init__(self, get_response):
        self.next = get_response

    def __call__(self, r):
        response = self.check(r) or self.next(r)
        if r.user.is_authenticated or r.path in ("/verify/", "/authenticator/"):
            add_never_cache_headers(response)
        return response

    def check(self, r):
        path = r.path_info
        if r.method == "POST" and path in (
            "/login/",
            "/accounts/login/",
            "/signup/",
            "/accounts/password_reset/",
            "/verify/",
            "/authenticator/",
        ):
            account = (
                str(r.user.pk)
                if r.user.is_authenticated
                else (
                    r.POST.get("username")
                    or r.POST.get("email")
                    or str(r.session.get("check", [None])[0])
                )
            )
            ip = (
                r.headers.get("X-Real-IP")
                if getattr(settings, "SECURE_PROXY_SSL_HEADER", None)
                else None
            )
            if exceeded("ip:" + (ip or r.META.get("REMOTE_ADDR", "")), 100) or exceeded(
                path.replace("/accounts/login/", "/login/")
                + account.strip().casefold(),
                12,
            ):
                return HttpResponse(
                    "Too many attempts. Try again in ten minutes.",
                    status=429,
                    headers={"Retry-After": "600"},
                )
        if (
            not getattr(settings, "ADMIN_MFA", False)
            or not r.user.is_authenticated
            or path in ("/accounts/logout/", "/authenticator/", "/verify/")
        ):
            return
        if r.session.get("mfa_user") != r.user.pk and privileged(r.user):
            return redirect("/authenticator/")


@transaction.atomic
def authenticator(r):
    if not r.user.is_authenticated:
        return redirect("/login/")
    if not getattr(settings, "ADMIN_MFA", False) and r.session.get("enroll_2fa") != r.user.pk:
        return redirect("/")
    if getattr(settings, "ADMIN_MFA", False) and not privileged(r.user) and r.session.get("enroll_2fa") != r.user.pk:
        return redirect("/")
    factor = Authenticator.objects.select_for_update().filter(user=r.user).first()
    if r.method == "POST" and not factor and r.POST.get("skip") == "1":
        r.session["mfa_user"] = r.user.pk
        r.session.pop("seed", None)
        r.session.pop("enroll_2fa", None)
        return redirect("/platform/" if r.user.is_superuser else "/")
    if not factor:
        if not r.user.email:
            return HttpResponse(
                "Ask the operator to configure your verified email.", status=403
            )
        if r.session.get("verified_until", 0) < time.time():
            if r.method == "POST":
                return challenge(r, r.user, enroll=True)
            return render(
                r, "factor.html", {"title": "Confirm your email", "can_skip": True}
            )
        if "seed" not in r.session:
            r.session["seed"] = (
                cipher().encrypt(pyotp.random_base32().encode()).decode()
            )
        seed = cipher().decrypt(r.session["seed"].encode()).decode()
    else:
        seed = cipher().decrypt(bytes(factor.secret)).decode()
    form = Code(r.POST or None)
    form.fields["code"].label = "Authenticator code"
    if r.method == "POST" and form.is_valid():
        step = int(time.time()) // 30
        if pyotp.TOTP(seed).verify(form.cleaned_data["code"], for_time=step * 30) and (
            not factor or step > factor.step
        ):
            if not factor:
                factor = Authenticator(
                    user=r.user, secret=cipher().encrypt(seed.encode())
                )
            factor.step = step
            factor.save()
            r.session.cycle_key()
            r.session.pop("seed", None)
            r.session.pop("verified_until", None)
            r.session.pop("enroll_2fa", None)
            r.session["mfa_user"] = r.user.pk
            return redirect("/platform/" if r.user.is_superuser else "/")
        form.add_error(None, "Enter a fresh code from your authenticator.")
    return render(
        r,
        "factor.html",
        {
            "title": "Two-step verification",
            "form": form,
            "seed": seed if not factor else "",
            "can_skip": not factor,
        },
    )
