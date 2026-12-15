from django.urls import path, include
from .access import SignIn, verify
from . import views as v

urlpatterns = [
    path("verify/", verify),
    path("accounts/login/", SignIn.as_view()),
    path("login/", SignIn.as_view(), name="login"),
    path("accounts/", include("django.contrib.auth.urls")),
    path("signup/", v.signup),
    path("", v.workspace),
    path("<slug:area>/", v.workspace),
    path("<slug:area>/<int:key>/", v.workspace),
]
