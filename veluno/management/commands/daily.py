from datetime import timedelta
from django.core.management.base import BaseCommand
from django.core.exceptions import PermissionDenied
from django.http import Http404
from django.utils.timezone import localdate
from veluno.models import Organization, Report, Snapshot, Leave
from veluno.workflows import execute


class Command(BaseCommand):
    help = "Create daily private reports and expire old snapshots and pending requests."

    def handle(self, **options):
        today = localdate()
        for org in Organization.objects.iterator():
            Snapshot.objects.filter(
                report__owner__org=org,
                created__lt=today - timedelta(days=org.retention),
            ).delete()
            if org.state not in ("active", "trial") or (
                org.expires and org.expires < today
            ):
                continue
            Leave.objects.filter(
                person__org=org, state="Pending", end__lt=today
            ).update(state="Expired")
            for pk, uid in Report.objects.filter(
                owner__org=org, daily=True
            ).values_list("pk", "owner__user_id"):
                try:
                    execute(pk, uid, org.pk)
                except (PermissionDenied, Http404):
                    self.stderr.write(f"Skipped unavailable report #{pk}")
