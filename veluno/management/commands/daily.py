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
        import time
        from veluno.models import Window, Notice, Member
        from veluno.policy import notify
        from django.db import transaction

        Window.objects.filter(expires__lte=int(time.time())).delete()
        for org in Organization.objects.iterator():
            Snapshot.objects.filter(
                report__owner__org=org,
                created__lt=today - timedelta(days=org.retention),
            ).delete()
            if org.state not in ("active", "trial") or (
                org.expires and org.expires < today
            ):
                continue
            if org.expires and (org.expires - today).days in (0, 1, 3, 7):
                for owner in Member.objects.filter(
                    org=org, status="Active", role="Owner", user__is_active=True
                ):
                    with transaction.atomic():
                        owner = Member.objects.select_for_update().get(
                            pk=owner.pk, org=org
                        )
                        key = f"expiry-{owner.pk}-{org.expires}-{today}"
                        if not Notice.objects.filter(reminder=key).exists():
                            notify(
                                owner,
                                "Subscription reminder",
                                f"Access is scheduled through {org.expires}. Check Billing for renewal details.",
                                reminder=key,
                            )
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
