from django.contrib.auth.views import LoginView
from django.contrib.auth import login
from django.contrib.auth.models import User
from django.core.mail import send_mail
from django.template.loader import render_to_string
from django.utils.crypto import salted_hmac, constant_time_compare
from django.shortcuts import redirect, render
from django import forms
from .models import SecondFactor, Authenticator
import secrets, time


def digest(code):
    return salted_hmac("veluno.verify", code).hexdigest()


def challenge(r, user, enroll=False):
    code = f"{secrets.randbelow(1000000):06d}"
    html = render_to_string(
        "email.html",
        {
            "heading": "Verify your email",
            "body": "Enter this six-digit code to continue signing in to Veluno HRMS.",
            "code": code,
            "note": "This code expires in five minutes.",
        },
    )
    send_mail(
        "Veluno verification",
        f"Your code is {code}. It expires in five minutes.",
        None,
        [user.email],
        html_message=html,
    )
    r.session.cycle_key()
    r.session["check"] = [
        user.pk,
        digest(code),
        time.time() + 300,
        5,
        enroll,
        user.get_session_auth_hash(),
    ]
    return redirect("/verify/")


class SignIn(LoginView):
    template_name = "login.html"

    def form_valid(self, form):
        user = form.get_user()
        from .guard import privileged
        from django.conf import settings

        if SecondFactor.objects.filter(user=user).exists() and not (
            getattr(settings, "ADMIN_MFA", False)
            and privileged(user)
            and Authenticator.objects.filter(user=user).exists()
        ):
            return challenge(self.request, user)
        return super().form_valid(form)


class Code(forms.Form):
    code = forms.RegexField(
        r"^\d{6}$",
        label="Six-digit email code",
        widget=forms.TextInput(
            attrs={"autocomplete": "one-time-code", "inputmode": "numeric"}
        ),
    )


def verify(r):
    check = r.session.get("check")
    if not check or check[2] < time.time() or check[3] <= 0:
        return redirect("/login/")
    form = Code(r.POST or None)
    if r.method == "POST":
        check[3] -= 1
        r.session["check"] = check
        user = User.objects.filter(pk=check[0], is_active=True).first()
        if (
            form.is_valid()
            and user
            and constant_time_compare(check[5], user.get_session_auth_hash())
            and constant_time_compare(check[1], digest(form.cleaned_data["code"]))
        ):
            del r.session["check"]
            if check[4]:
                if r.user != user:
                    return redirect("/login/")
                SecondFactor.objects.get_or_create(user=user)
                r.session["verified_until"] = time.time() + 300
            else:
                login(r, user)
            return redirect("/")
        form.add_error(None, "Check the code or sign in again.")
    return render(r, "login.html", {"form": form, "title": "Verify your email"})
