import csv
from datetime import datetime
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils.timezone import localtime, is_naive
from veluno.models import Member, Punch
from veluno.policy import identity, require, HR, log


class Command(BaseCommand):
    help = "Import attendance terminal CSV with member_id,arrival,departure. Never import biometric templates."

    def add_arguments(self, p):
        p.add_argument("org", type=int)
        p.add_argument("actor", type=int)
        p.add_argument("file")
        p.add_argument("--commit", action="store_true")

    @transaction.atomic
    def handle(self, **o):
        actor = identity(o["actor"], o["org"])
        require(actor.role in HR)
        count = 0
        with open(o["file"], encoding="utf-8-sig", newline="") as stream:
            for row in csv.DictReader(stream):
                person = Member.objects.get(
                    pk=row["member_id"], org=actor.org, status="Active"
                )
                a, b = [
                    datetime.fromisoformat(row[k]) for k in ("arrival", "departure")
                ]
                if (
                    is_naive(a)
                    or is_naive(b)
                    or b <= a
                    or localtime(a).date() != localtime(b).date()
                ):
                    raise CommandError(
                        "Expected ordered same-day timestamps with timezone"
                    )
                item, created = Punch.objects.get_or_create(
                    person=person,
                    day=localtime(a).date(),
                    defaults=dict(arrival=a, departure=b, source="Terminal"),
                )
                if not created and (item.arrival != a or item.departure != b):
                    raise CommandError("Existing punch differs. No rows changed.")
                count += created
        log(actor, f"Imported {count} terminal punches")
        if not o["commit"]:
            transaction.set_rollback(True)
        self.stdout.write(
            f"{count} new records · " + ("committed" if o["commit"] else "dry run")
        )
