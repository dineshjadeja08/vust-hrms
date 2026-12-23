from .guard import authenticator
from django.urls import path, include
from django.contrib.auth import views as auth_views
from .access import SignIn, verify
from . import views as v, business
from django.views.generic import TemplateView

urlpatterns = [
    path("authenticator/", authenticator),
    path("welcome/", business.landing),
    path("platform/", business.console),
    path("billing/<int:org_id>/invoice/<int:pk>/", business.invoice),
    path("billing/<int:org_id>/", business.billing),
    path("events/razorpay/", business.webhook),
    path("health/ready/", business.ready),
    path(
        "worker.js",
        TemplateView.as_view(
            template_name="worker.js", content_type="application/javascript"
        ),
    ),
    path("verify/", verify),
    path("accounts/login/", SignIn.as_view()),
    path("login/", SignIn.as_view(), name="login"),
    path(
        "accounts/password_reset/",
        auth_views.PasswordResetView.as_view(
            html_email_template_name="registration/password_reset_email_html.html"
        ),
        name="password_reset",
    ),
    path("accounts/", include("django.contrib.auth.urls")),
    path("signup/", v.signup),
    path("ai-chat/", v.ai_chat),
    path(
        "privacy/",
        TemplateView.as_view(
            template_name="privacy.html",
            extra_context={"title": "Privacy Policy"},
        ),
    ),
    path(
        "terms/",
        TemplateView.as_view(
            template_name="terms.html",
            extra_context={"title": "Terms of Service"},
        ),
    ),
    path(
        "about/",
        TemplateView.as_view(
            template_name="about.html",
            extra_context={"title": "About"},
        ),
    ),
    path("", v.home),
    path("<slug:area>/", v.workspace),
    path("<slug:area>/<int:key>/", v.workspace),
]
