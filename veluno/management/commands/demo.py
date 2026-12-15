from datetime import timedelta
from django.core.management.base import BaseCommand, CommandError
from django.utils.timezone import localdate
from django.db import transaction
from django.contrib.auth.models import User
from veluno.models import Organization, Member, Leave, Run, Line
from veluno.models import Opening, Applicant, Holiday, Event, Punch
import secrets


class Command(BaseCommand):
    @transaction.atomic
    def handle(self, **kwargs):
        if Organization.objects.exists():
            raise CommandError("Use an empty preview database.")
        org = Organization.objects.create(
            name="Willow Studio",
            cycle="Monthly",
            seats=50,
            plan="Growth",
            state="active",
            export_enabled=True,
        )
        today = localdate()
        run = Run.objects.create(org=org, period=today.strftime("%Y-%m"))
        prev = Run.objects.create(
            org=org,
            period=(today.replace(day=1) - timedelta(days=1)).strftime("%Y-%m"),
            final=True,
        )
        password = secrets.token_urlsafe(15)
        boss = None
        for first, last, role, title, dept in [
            ("Anika", "Rao", "HR Admin", "People lead", "People"),
            ("Arun", "Das", "Manager", "Design lead", "Design"),
            ("Mira", "Roy", "Employee", "Designer", "Design"),
            ("Dev", "Shah", "Employee", "Analyst", "Finance"),
        ]:
            user = User.objects.create_user(
                first.lower(),
                email=first.lower() + "@example.invalid",
                password=password,
                first_name=first,
                last_name=last,
            )
            person = Member.objects.create(
                org=org,
                user=user,
                role=role,
                onboarded=True,
                department=dept,
                joined=today - timedelta(days=395),
                title=title,
                location="Chennai",
                manager=boss if dept == "Design" else None,
            )
            if role == "Manager":
                boss = person
            if role == "Employee":
                Leave.objects.create(person=person, start=today, end=today)
            for period in [run, prev]:
                Line.objects.create(
                    run=period,
                    person=person,
                    gross=54000,
                    deductions=4200,
                    employer=2100,
                )
        from django.utils.timezone import now

        hr = Member.objects.get(org=org, user__username="anika")
        names = "Nina Bose|Riya Nair|Kiran Shah|Isha Patel|Alex Chen|Nila Kumar|Rohan Roy|Adam Cole|Tina George|Meera Sen|Sara Jain|Ryan Thomas|Mia Park|Ali Khan|Anya Das|Kabir Raj|Lina Bose|Adi Kapoor|Leah Paul|Joel Singh".split(
            "|"
        )
        for i, name in enumerate(names):
            first, last = name.split()
            user = User.objects.create_user(
                f"example{i}", first_name=first, last_name=last
            )
            user.is_active = False
            user.save()
            department = [
                "Engineering",
                "Sales",
                "Engineering",
                "Operations",
                "Design",
                "People",
                "Engineering",
                "Sales",
            ][i % 8]
            p = Member.objects.create(
                org=org,
                user=user,
                role="Employee",
                department=department,
                onboarded=i < 17,
                employment=(
                    "Contractor"
                    if i in (1, 6, 8, 14, 17)
                    else "Part time" if i in (3, 12) else "Full time"
                ),
                joined=today - timedelta(days=360 - i * 18),
                location="Chennai",
                title={
                    "Engineering": "Engineer",
                    "Sales": "Account executive",
                    "Design": "Designer",
                    "Operations": "Coordinator",
                    "People": "Recruiter",
                }[department],
            )
            Line.objects.create(
                run=run,
                person=p,
                gross=42000 + i * 800,
                deductions=3200,
                employer=1700,
                issue="Verify allowance with payroll." if i > 16 else "",
            )
            if i in (0, 1, 2, 3, 4):
                day = today + timedelta(days=[1, 3, 5, 0, 10][i])
                Leave.objects.create(
                    person=p,
                    start=day,
                    end=day + timedelta(days=i % 3),
                    state="Pending" if i == 0 else "Approved",
                    category="Personal" if i % 2 else "Annual",
                )
        for person in Member.objects.filter(org=org).exclude(
            user__username__in=["example3", "mira"]
        ):
            Punch.objects.create(person=person, day=today, arrival=now())
        for action in [
            "Updated leave policy",
            "Created a payroll draft",
            "Opened a design role",
            "Reviewed attendance",
        ]:
            Event.objects.create(actor=hr, action=action)
        for label in ["Account executive", "Platform engineer", "Operations lead"]:
            Opening.objects.create(org=org, title=label)
        opening = Opening.objects.create(
            org=org,
            title="Product designer",
            department="Design",
            recruiter=hr,
            manager=boss,
            interviewer=Member.objects.get(org=org, user__username="mira"),
        )
        for i, stage in enumerate(["Applied", "Screening", "Interview", "Offer"]):
            Applicant.objects.create(
                job=opening,
                name=["Aria Sen", "Leela Kumar", "Ravi Nath", "Tara Iyer"][i],
                email=f"candidate{i}@example.invalid",
                stage=stage,
                applied=today - timedelta(days=i + 1),
                tags="Design systems",
                source="Referral",
            )
        for i, name in enumerate(
            [
                "Neha Menon",
                "Luca Hill",
                "Irfan Malik",
                "Asha Shah",
                "Mohan Iyer",
                "Elise Gray",
                "Liam Cole",
                "Nora Das",
            ]
        ):
            Applicant.objects.create(
                job=opening,
                name=name,
                applied=today - timedelta(days=i + 2),
                email=f"sample{i}@example.invalid",
                stage=["Applied", "Screening", "Assessment", "Interview", "Offer"][
                    i % 5
                ],
                tags=["Research", "Figma", "UX writing", "Remote"][i % 4],
                source="Careers page",
            )
        Holiday.objects.create(
            org=org, day=today + timedelta(days=12), name="Company holiday"
        )
        self.stdout.write(
            "Local demo only. anika / arun / mira / dev share " + password
        )
