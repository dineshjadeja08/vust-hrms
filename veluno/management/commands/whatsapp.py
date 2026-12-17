import os, requests
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.core.exceptions import PermissionDenied
from veluno.models import Notice
from veluno.policy import identity


class Command(BaseCommand):
    help = "Deliver opted-in generic workspace alerts with a preapproved WhatsApp utility template."

    def add_arguments(self, p):
        p.add_argument("--send", action="store_true")

    def handle(self, **o):
        queue = Notice.objects.filter(delivery="pending")
        if not o["send"]:
            self.stdout.write(f"{queue.count()} pending. Dry run.")
            return
        keys = [
            "WHATSAPP_VERSION",
            "WHATSAPP_NUMBER_ID",
            "WHATSAPP_TOKEN",
            "WHATSAPP_TEMPLATE",
        ]
        if not all(os.getenv(k) for k in keys):
            raise CommandError("WhatsApp is unconfigured")
        version, number, token, template = [os.environ[k] for k in keys]
        for pk in list(queue.values_list("pk", flat=True)[:100]):
            with transaction.atomic():
                n = queue.select_for_update().filter(pk=pk).first()
                if not n:
                    continue
                try:
                    person = identity(n.person.user_id, n.person.org_id)
                    if (
                        not person.user.is_active
                        or person.pk != n.person_id
                        or n.recipient != person.user_id
                        or n.workspace != person.org_id
                    ):
                        person = None
                except PermissionDenied:
                    person = None
                phone = (
                    person.preferences.get("phone")
                    if person and person.preferences.get("consent")
                    else None
                )
                n.delivery = "sending" if phone else "off"
                n.save()
            if not phone:
                continue
            try:
                result = requests.post(
                    f"https://graph.facebook.com/{version}/{number}/messages",
                    headers={"Authorization": "Bearer " + token},
                    json={
                        "messaging_product": "whatsapp",
                        "to": phone.lstrip("+"),
                        "type": "template",
                        "template": {
                            "name": template,
                            "language": {
                                "code": os.getenv("WHATSAPP_LANGUAGE", "en_US")
                            },
                        },
                    },
                    timeout=10,
                )
                result.raise_for_status()
                state = "accepted"
            except requests.RequestException:
                state = "review"
            Notice.objects.filter(pk=pk, person=person).update(delivery=state)
