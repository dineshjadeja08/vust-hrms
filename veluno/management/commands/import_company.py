import json
from decimal import Decimal
from pathlib import Path
from uuid import uuid4
from django.contrib.auth.models import User
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from veluno.models import (
    Organization,
    Member,
    Holiday,
    DayRecord,
    Leave,
    Opening,
    Applicant,
    Run,
    Line,
    STAGES,
)
from veluno.policy import log


class Command(BaseCommand):
    help = (
        "Import a staging export into a new isolated organization. Default rolls back."
    )

    def add_arguments(self, p):
        p.add_argument("path")
        for key in ["company", "name", "owner"]:
            p.add_argument("--" + key, required=True)
        p.add_argument("--commit", action="store_true")

    @transaction.atomic
    def handle(self, **o):
        d = json.loads(Path(o["path"]).read_text(encoding="utf8"))
        company = o["company"]
        if (
            str(d["company"]) != company
            or Organization.objects.filter(source_company=company).exists()
        ):
            raise CommandError("Company mismatch or already imported")
        owner = User.objects.get(username=o["owner"], is_active=True)
        org = Organization.objects.create(
            source_company=company,
            name=o["name"],
            state="suspended",
            seats=max(10, len(d["employees"]) + 1),
        )
        actor = Member.objects.create(org=org, user=owner, role="Owner")
        people = {}
        for row in d["employees"]:
            key = str(row["pk"])
            if key in people:
                raise CommandError("Duplicate employee")
            user = User.objects.create_user(
                "import-" + uuid4().hex,
                password=None,
                is_active=False,
                first_name=row["firstname"] or "",
                last_name=row["lastname"] or "",
                email=row["email"] or "",
            )
            people[key] = Member.objects.create(
                org=org,
                user=user,
                role="Employee",
                source_employee=key,
                status="Inactive" if row["is_blocked"] else "Active",
                department=row.get("department__name") or "",
                title=row.get("designation__name") or "",
                joined=row.get("joindate"),
            )

        def member(x):
            key = str(x["employee_id"])
            if key not in people:
                raise CommandError("Unmapped employee")
            return people[key]

        for row in d["leave"]:
            if (
                row.get("leavetype__company_id")
                and str(row["leavetype__company_id"]) != company
            ):
                raise CommandError("Unmapped leave policy")
            state = row["status"].capitalize()
            if (
                state not in ("Approved", "Rejected", "Cancelled", "Expired", "Pending")
                or not row["startdate"]
                or not row["enddate"]
                or row["enddate"] < row["startdate"]
            ):
                raise CommandError("Review leave state or dates")
            Leave.objects.create(
                person=member(row),
                start=row["startdate"],
                end=row["enddate"],
                imported_days=row["leave_days"],
                state=state,
                category=row.get("leavetype__name") or "Annual",
            )
        for row in d["attendance"]:
            DayRecord.objects.create(
                person=member(row),
                day=row["date"],
                status=row["status"].capitalize(),
                reason="Imported attendance",
            )
        for row in d["holidays"]:
            Holiday.objects.create(org=org, day=row["date"], name=row["name"])
        jobs = {
            str(j["pk"]): Opening.objects.create(
                org=org,
                title=j["job_title"],
                active=j["status"].lower() in ("open", "active"),
            )
            for j in d["jobs"]
        }
        applicants = {str(a["pk"]): a for a in d["candidates"]}
        for row in d["applications"]:
            if row["is_blocked"]:
                continue
            c = applicants.get(str(row["candidate_id"]))
            job = jobs.get(str(row["job_id"]))
            if not c or not job:
                raise CommandError("Check application mapping")
            stage = (row["hiring_status"] or "Applied").capitalize()
            if stage == "Not an applicant":
                continue
            stage = {
                "Applicant": "Applied",
                "Assign task": "Screening",
                "Interview scheduled": "Interview",
                "Interview done": "Interview",
                "Cancelled/rejected": "Declined",
            }.get(stage, stage)
            if stage not in STAGES:
                raise CommandError("Map hiring stage " + stage)
            Applicant.objects.create(
                job=job,
                name=" ".join([c["first_name"] or "", c["last_name"] or ""]).strip(),
                email=c["email"],
                stage=stage,
            )
        ledger = {str(x["pk"]): x for x in d["salary"]}
        amounts = {
            pk: {"Additions": Decimal(0), "Deductions": Decimal(0)} for pk in ledger
        }
        for row in d["components"]:
            pk = str(row["salary_id"])
            if (
                pk not in ledger
                or member(ledger[pk]) != member(row)
                or row["category"] not in amounts[pk]
            ):
                raise CommandError("Check salary component mapping")
            amounts[pk][row["category"]] += Decimal(str(row["field_value"]))
        for key, row in ledger.items():
            run, _ = Run.objects.get_or_create(org=org, period=row["date"][:7])
            gross = amounts[key]["Additions"]
            deductions = amounts[key]["Deductions"]
            issue = "Verify employer contribution and roster."
            if gross - deductions != Decimal(str(row["net_salary"])):
                issue = "Net differs from ledger. " + issue
            Line.objects.create(
                person=member(row),
                run=run,
                gross=gross,
                deductions=deductions,
                employer=0,
                issue=issue,
            )
        log(actor, "Imported staging snapshot")
        self.stdout.write(
            f"Organization {org.pk}, employees {len(people)}, salary lines {len(ledger)}, jobs {len(jobs)}"
        )
        if not o["commit"]:
            self.stdout.write("Dry run rolled back")
            transaction.set_rollback(True)
