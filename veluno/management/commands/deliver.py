from datetime import timedelta
from django.core.management.base import BaseCommand
from django.core.exceptions import PermissionDenied
from django.core.mail import send_mail
from django.template.loader import render_to_string
from django.db import transaction
from django.db.models import Q
from django.utils.timezone import now
from veluno.models import Notice
from veluno.policy import identity


class Command(BaseCommand):
    help = "Send generic queued alerts after rechecking the recipient. No delivery without --send."

    def add_arguments(self, p):
        p.add_argument("--send", action="store_true")

    def handle(self, **o):
        items = (
            Notice.objects.filter(mail_state="pending")
            .filter(Q(retry_at=None) | Q(retry_at__lte=now()))
            .order_by("pk")
        )
        if not o["send"]:
            self.stdout.write(f"{items.count()} due. Dry run.")
            return
        for pk in list(items.values_list("pk", flat=True)[:100]):
            with transaction.atomic():
                item = items.select_for_update().filter(pk=pk).first()
                if not item:
                    continue
                try:
                    person = identity(item.recipient, item.workspace)
                    if (
                        person.pk != item.person_id
                        or not person.user.email
                        or not person.user.is_active
                    ):
                        raise PermissionDenied
                except PermissionDenied:
                    item.mail_state = "off"
                    item.save()
                    continue
                item.attempts += 1
                item.mail_state = "sending"
                item.save()
            try:
                html = render_to_string(
                    "email.html",
                    {
                        "heading": "Workspace update",
                        "body": "You have a new notification. Sign in to Veluno and open Notifications to review it.",
                    },
                )
                sent = send_mail(
                    "Veluno · Workspace update",
                    "You have a new notification. Sign in to Veluno and open Notifications to review it.",
                    None,
                    [person.user.email],
                    html_message=html,
                )
            except (OSError, ValueError):
                sent = 0
            Notice.objects.filter(pk=pk, mail_state="sending").update(
                mail_state=(
                    "sent" if sent else "review" if item.attempts >= 4 else "pending"
                ),
                retry_at=now() + timedelta(minutes=5**item.attempts),
            )
