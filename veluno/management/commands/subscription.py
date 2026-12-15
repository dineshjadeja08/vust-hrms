from django.core.management.base import BaseCommand, CommandError
from django.core.validators import URLValidator
from django.db import transaction
from datetime import date
from veluno.models import Organization, Member
from veluno.policy import log


class Command(BaseCommand):
    help = "Apply a verified subscription change as an operator."

    def add_arguments(self, p):
        p.add_argument("org", type=int)
        p.add_argument("--confirm", required=True)
        p.add_argument(
            "--plan",
            choices=["Starter", "Growth", "Professional", "Enterprise", "Business"],
            required=True,
        )
        p.add_argument(
            "--state",
            choices=["active", "suspended", "expired", "trial"],
            required=True,
        )
        p.add_argument("--seats", type=int, required=True)
        p.add_argument("--until", type=date.fromisoformat)
        p.add_argument("--portal", default="")

    @transaction.atomic
    def handle(self, **o):
        org = Organization.objects.select_for_update().get(pk=o["org"])
        if org.name != o["confirm"] or o["seats"] < 1:
            raise CommandError("Check workspace name and seats")
        if o["portal"]:
            URLValidator(schemes=["https"])(o["portal"])
        if o["state"] == "trial" and not o["until"]:
            raise CommandError("Trial expiry required")
        for key in ("state", "plan", "portal", "seats"):
            setattr(org, key, o[key])
        org.suspended_by_operator = org.state == "suspended"
        org.expires = o["until"]
        org.export_enabled = org.plan != "Starter" or org.state == "trial"
        org.save()
        self.stdout.write(f"{org.name} · {org.plan} · {org.seats} seats · {org.state}")
