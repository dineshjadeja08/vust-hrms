from django.core.management.base import BaseCommand, CommandError
from django.contrib.auth.models import User
from django.db import transaction
from veluno.models import Member, Event


class Command(BaseCommand):
    help = "Attach a verified existing account to an imported employee after independent identity checks."

    def add_arguments(self, p):
        p.add_argument("org", type=int)
        p.add_argument("employee")
        p.add_argument("username")
        p.add_argument("--confirm", required=True)

    @transaction.atomic
    def handle(self, **o):
        person = Member.objects.select_for_update().get(
            org_id=o["org"], source_employee=o["employee"], status="Active"
        )
        target = User.objects.get(username=o["username"], is_active=True)
        if (
            person.user.is_active
            or not person.user.email
            or person.user.email.casefold() != target.email.casefold()
            or person.org.name != o["confirm"]
            or Member.objects.filter(org=person.org, user=target).exists()
        ):
            raise CommandError("Review identity and organization before linking.")
        person.user = target
        person.save(update_fields=["user"])
        self.stdout.write(f"Linked member {person.pk} to account {target.pk}")
