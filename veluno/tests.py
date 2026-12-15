from django.test import TestCase
from django.contrib.auth.models import User
from django.core.exceptions import PermissionDenied
from django.utils.timezone import localdate
from .models import Organization, Member, Run, Line, Leave, Event
from .policy import export_job


class Workflow(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.a = Organization.objects.create(name="A", export_enabled=True)
        cls.b = Organization.objects.create(name="B")

        def make(name, role="Employee", org=cls.a, manager=None):
            return Member.objects.create(
                org=org,
                user=User.objects.create(username=name, first_name=name),
                role=role,
                manager=manager,
            )

        cls.hr = make("Helen", "HR Admin")
        cls.boss = make("Manny", "Manager")
        cls.emp = make("Ellie", manager=cls.boss)
        cls.peer = make("Samuel")
        cls.other = make("Outsider", org=cls.b)
        cls.period_run = Run.objects.create(org=cls.a, period="2026-08")
        for p in [cls.hr, cls.boss, cls.emp, cls.peer]:
            Line.objects.create(
                run=cls.period_run, person=p, gross=100, deductions=10, employer=5
            )

    def setUp(self):
        self.client.force_login(self.hr.user)

    def test_pages(self):
        for url in [
            "/",
            "/time/",
            "/people/",
            "/people/1/",
            "/settings/",
            "/leave/",
            "/payroll/",
            "/payroll/1/",
            "/reports/",
            "/hiring/",
        ]:
            self.assertEqual(self.client.get(url).status_code, 200, url)

    def test_directory(self):
        self.assertNotContains(self.client.get("/people/"), "Outsider")
        self.assertEqual(self.client.get(f"/people/{self.other.pk}/").status_code, 404)

    def test_export(self):
        self.assertNotContains(self.client.post("/export/"), "Outsider")
        self.client.force_login(self.emp.user)
        self.assertEqual(self.client.post("/export/").status_code, 403)

    def test_worker(self):
        with self.assertRaises(PermissionDenied):
            export_job(self.hr.user_id, self.b.pk)
        self.hr.role = "Employee"
        self.hr.save()
        with self.assertRaises(PermissionDenied):
            export_job(self.hr.user_id, self.a.pk)

    def test_manager(self):
        self.client.force_login(self.boss.user)
        self.assertNotContains(self.client.get("/people/"), "Samuel")
        for p, expected in [
            (self.peer, 404),
            (self.other, 404),
            (self.emp, 302),
            (self.boss, 404),
        ]:
            x = Leave.objects.create(person=p, start=localdate(), end=localdate())
            path = f"/leave/{x.pk}/"
            self.assertEqual(
                self.client.post(path, {"state": "Approved"}).status_code, expected
            )
            x.refresh_from_db()
            self.assertEqual(x.state, "Approved" if expected == 302 else "Pending")
            if expected == 302:
                self.assertEqual(
                    self.client.post(path, {"state": "Rejected"}).status_code, 404
                )

    def test_request(self):
        self.client.force_login(self.emp.user)
        data = dict(start=localdate(), end=localdate())
        self.assertEqual(self.client.post("/leave/", data).status_code, 302)
        self.assertContains(self.client.post("/leave/", data), "already have")

    def test_final(self):
        path = f"/payroll/{self.period_run.pk}/"
        self.client.get(path)
        data = {"confirm": self.period_run.period}
        self.assertEqual(self.client.post(path, {"confirm": "wrong"}).status_code, 403)
        self.assertEqual(self.client.post(path, data).status_code, 302)
        self.assertEqual(self.client.post(path, data).status_code, 403)
        self.assertTrue(Event.objects.filter(action__startswith="Finalized").exists())
        self.client.force_login(self.emp.user)
        self.assertEqual(self.client.get(path).status_code, 403)
        for p, expected in [(self.emp, 200), (self.peer, 404)]:
            self.assertEqual(
                self.client.get(f"/slip/{Line.objects.get(person=p).pk}/").status_code,
                expected,
            )

    def test_exception(self):
        self.client.get("/payroll/1/")
        Line.objects.filter(person=self.emp).update(deductions=200)
        self.assertEqual(
            self.client.post(
                "/payroll/1/", {"confirm": self.period_run.period}
            ).status_code,
            403,
        )

    def test_other_period(self):
        run = Run.objects.create(org=self.b, period="2026-08")
        self.assertEqual(self.client.get(f"/payroll/{run.pk}/").status_code, 404)

    def test_suspended(self):
        self.a.state = "suspended"
        self.a.save()
        self.assertEqual(self.client.get("/people/").status_code, 403)

    def test_onboarding(self):
        from django.core import mail

        self.client.logout()
        new = {
            "username": "newowner",
            "company": "Spruce",
            "email": "owner@example.com",
            "password1": "Preview-demo-842B",
            "password2": "Preview-demo-842B",
        }
        self.assertEqual(self.client.post("/signup/", new).status_code, 302)
        self.assertContains(self.client.get("/settings/"), "Spruce")
        values = {
            "name": "Spruce",
            "cycle": "Monthly",
            "department": "People",
            "allowance": 20,
        }
        self.assertContains(self.client.post("/settings/", values), "Apply changes")
        self.assertEqual(
            self.client.post("/settings/", dict(values, apply="1")).status_code, 302
        )
        self.assertEqual(
            self.client.post("/settings/", {"invite": "team@example.com"}).status_code,
            302,
        )
        link = mail.outbox[0].body.split()[-1]
        self.client.logout()
        self.assertEqual(
            self.client.post(link, dict(new, username="team")).status_code, 302
        )
        self.assertEqual(self.client.get(link).status_code, 404)

    def test_switch(self):
        second = Member.objects.create(org=self.b, user=self.hr.user, role="Employee")
        self.assertEqual(
            self.client.post("/switch/", {"membership": second.pk}).status_code, 302
        )
        self.assertEqual(self.client.get("/settings/").status_code, 403)
        self.assertNotContains(self.client.get("/people/"), "Ellie")

    def test_time(self):
        for action in ("start", "start", "stop"):
            self.assertEqual(
                self.client.post("/time/", {"action": action}).status_code, 302
            )
        self.assertIsNotNone(self.hr.punch_set.get().departure)

    def test_recruiting_scope(self):
        from .models import Opening, Applicant, Note

        job = Opening.objects.create(
            org=self.a, title="Developer", manager=self.boss, interviewer=self.emp
        )
        app = Applicant.objects.create(job=job, name="Jo", email="jo@example.org")
        Note.objects.create(actor=self.hr, candidate=app, kind="Notes", body="HR-only")
        url = f"/hiring/{app.pk}/"
        self.client.force_login(self.emp.user)
        self.assertNotContains(self.client.get(url), "HR-only")
        self.assertEqual(
            self.client.post(url, {"action": "move", "stage": "Hired"}).status_code, 403
        )
        self.assertEqual(
            self.client.post(
                url, {"action": "note", "kind": "Feedback", "body": "Good"}
            ).status_code,
            302,
        )
        self.client.force_login(self.boss.user)
        self.assertEqual(
            self.client.post(url, {"action": "move", "stage": "Offer"}).status_code, 302
        )
        for p in [self.peer, self.other]:
            self.client.force_login(p.user)
            self.assertEqual(self.client.get(url).status_code, 404)

    def test_document_access(self):
        from .models import Document

        doc = Document.objects.create(
            owner=self.hr, person=self.emp, title="contract", data=b"%PDF-content"
        )
        for p, status in [
            (self.emp, 200),
            (self.boss, 403),
            (self.peer, 403),
            (self.other, 404),
        ]:
            self.client.force_login(p.user)
            self.assertEqual(self.client.get(f"/file/{doc.pk}/").status_code, status)

    def test_reports(self):
        from .models import Report, Snapshot
        from .workflows import execute
        from django.core.management import call_command

        report = Report.objects.create(owner=self.hr, dataset="Directory", daily=True)
        call_command("daily")
        call_command("daily")
        self.assertEqual(Snapshot.objects.count(), 1)
        self.assertNotIn("Outsider", str(Snapshot.objects.get().data))
        self.hr.role = "Employee"
        self.hr.save()
        with self.assertRaises(PermissionDenied):
            execute(report.pk, self.hr.user_id, self.a.pk)
        self.assertEqual(
            self.client.post(f"/reports/{report.pk}/", {"snapshot": 1}).status_code, 403
        )

    def test_adjustments(self):
        from .models import DayRecord

        self.client.force_login(self.boss.user)
        for p, status in [
            (self.emp, 302),
            (self.other, 404),
            (self.peer, 404),
            (self.boss, 403),
        ]:
            self.assertEqual(
                self.client.post(
                    f"/correct/{p.pk}/",
                    dict(day=localdate(), status="Present", reason="Confirmed by lead"),
                ).status_code,
                status,
            )
        self.assertEqual(DayRecord.objects.get().person, self.emp)

    def test_pay_wizard(self):
        self.assertEqual(
            self.client.post("/create/", {"period": "2028-05"}).status_code, 302
        )
        run = Run.objects.get(period="2028-05")
        data = dict(
            person=self.other.pk, gross=100, employer=20, deductions=10, issue=""
        )
        url = f"/prepare/{run.pk}/"
        self.assertEqual(self.client.post(url, data).status_code, 200)
        self.assertFalse(run.line_set.exists())
        self.assertEqual(
            self.client.post(url, dict(data, person=self.emp.pk)).status_code, 302
        )
        self.assertEqual(run.line_set.get().net, 90)
        self.assertEqual(
            self.client.post(
                f"/payroll/{run.pk}/", {"confirm": run.period}
            ).status_code,
            403,
        )

    def test_enrollment_login(self):
        import re
        from django.core import mail

        u = self.emp.user
        u.email = "ellie@example.com"
        u.set_password("Test-verification-9284")
        u.save()
        self.client.force_login(u)

        def verify():
            code = re.search(r"\d{6}", mail.outbox[-1].body).group()
            self.assertEqual(
                self.client.post("/verify/", {"code": code}).status_code, 302
            )

        self.client.post("/enroll/")
        verify()
        for url in ["/accounts/login/", "/login/"]:
            self.client.logout()
            response = self.client.post(
                url, {"username": u.username, "password": "Test-verification-9284"}
            )
            self.assertEqual(response.url, "/verify/")
            self.assertEqual(self.client.get("/").status_code, 302)
            verify()
            self.assertEqual(self.client.get("/").status_code, 200)

    def test_trial(self):
        from datetime import timedelta

        self.a.expires = localdate() - timedelta(days=1)
        self.a.save()
        self.assertEqual(self.client.get("/people/").status_code, 403)
        with self.assertRaises(PermissionDenied):
            export_job(self.hr.user_id, self.a.pk)

    def test_import(self):
        from tempfile import TemporaryDirectory
        from pathlib import Path
        from django.core.management import call_command
        from django.core.management.base import CommandError
        from .models import DayRecord, Applicant
        import json

        d = dict(
            company="abc",
            employees=[
                dict(
                    pk="e",
                    firstname="Kim",
                    lastname="Lee",
                    email="k@example.org",
                    is_blocked=False,
                )
            ],
            attendance=[dict(employee_id="e", date="2025-05-01", status="half-day")],
            leave=[
                dict(
                    employee_id="e",
                    startdate="2025-05-01",
                    enddate="2025-05-03",
                    leave_days=2,
                    status="Approved",
                )
            ],
            holidays=[],
            jobs=[dict(pk=1, job_title="Lead", status="Open")],
            applications=[
                dict(
                    job_id=1,
                    candidate_id=2,
                    hiring_status="Interview Scheduled",
                    is_blocked=False,
                )
            ],
            candidates=[
                dict(pk=2, first_name="Joe", last_name="Smith", email="joe@example.com")
            ],
            salary=[dict(pk=1, employee_id="e", date="2025-05-01", net_salary="50.00")],
            components=[
                dict(
                    employee_id="e", salary_id=1, category="Additions", field_value="80"
                )
            ],
        )
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "input.json"
            path.write_text(json.dumps(d))

            def load(**kwargs):
                call_command(
                    "import_company",
                    str(path),
                    company="abc",
                    name="Imported",
                    owner="Helen",
                    **kwargs,
                )

            load()
            self.assertFalse(Organization.objects.filter(source_company="abc").exists())
            load(commit=True)
            org = Organization.objects.get(source_company="abc")
            self.assertEqual(org.state, "suspended")
            self.assertEqual(Leave.objects.get(person__org=org).days, 2)
            self.assertEqual(DayRecord.objects.get(person__org=org).status, "Half-day")
            self.assertEqual(Applicant.objects.get(job__org=org).stage, "Interview")
            self.assertIn("Net differs", Line.objects.get(run__org=org).problem)
            with self.assertRaises(CommandError):
                load(commit=True)

    def test_hiring_forms(self):
        self.assertNotContains(self.client.get("/hiring/"), "This field is required")
        from .models import Opening, Applicant

        self.assertEqual(
            self.client.post(
                "/hiring/", dict(action="open", title="Accounts", manager=self.boss.pk)
            ).status_code,
            302,
        )
        self.assertEqual(
            self.client.post(
                "/hiring/",
                dict(
                    action="add",
                    name="Jane",
                    email="jane@example.com",
                    job=Opening.objects.get().pk,
                ),
            ).status_code,
            302,
        )
        self.assertEqual(Applicant.objects.get().stage, "Applied")

    def test_cancel(self):
        self.client.force_login(self.emp.user)
        item = Leave.objects.create(person=self.emp, start=localdate(), end=localdate())
        self.client.post(f"/cancel/{item.pk}/")
        item.refresh_from_db()
        self.assertEqual(item.state, "Cancelled")

    def test_bulk(self):
        self.assertContains(self.client.get("/bulk/"), "Preview changes")
        data = {"member": [self.emp.pk, self.peer.pk], "department": "Growth"}
        self.assertEqual(
            self.client.post("/bulk/", dict(data, confirm="yes")).status_code, 403
        )
        self.assertContains(self.client.post("/bulk/", data), "2 employees")
        self.assertEqual(
            self.client.post("/bulk/", dict(data, confirm="yes")).status_code, 302
        )
        self.assertEqual(Member.objects.filter(department="Growth").count(), 2)
        self.assertEqual(
            self.client.post("/bulk/", dict(data, member=[self.other.pk])).status_code,
            403,
        )

    def test_changed_pay(self):
        path = f"/payroll/{self.period_run.pk}/"
        self.client.get(path)
        Line.objects.filter(person=self.emp).update(gross=111)
        self.assertEqual(
            self.client.post(path, {"confirm": self.period_run.period}).status_code, 403
        )

    def test_stale_form_after_switch(self):
        member = Member.objects.create(org=self.b, user=self.hr.user, role="HR Admin")
        self.client.post("/switch/", {"membership": member.pk})
        self.assertEqual(
            self.client.post(
                "/time/", {"action": "start", "workspace_id": self.a.pk}
            ).status_code,
            403,
        )
        self.assertFalse(member.punch_set.exists())

    def test_subscriptions(self):
        from django.core.management import call_command

        call_command(
            "subscription",
            str(self.a.id),
            confirm="A",
            plan="Starter",
            state="active",
            seats=2,
        )
        self.assertEqual(
            self.client.post("/settings/", {"invite": "new@example.com"}).status_code,
            403,
        )
        self.assertEqual(self.client.post("/export/").status_code, 403)

    def test_dashboard_scope(self):
        from .models import Opening, Applicant

        self.other.department = "Hidden division"
        self.other.save()
        job = Opening.objects.create(org=self.b, title="Private opening")
        Applicant.objects.create(
            job=job, name="Private applicant", email="private@example.org"
        )
        page = self.client.get("/?months=6")
        self.assertEqual(page.context["current_count"], 4)
        self.assertEqual(page.context["candidate_total"], 0)
        self.assertNotContains(page, "Hidden division")
        self.assertNotContains(self.client.get("/teams/"), "Hidden division")
        self.assertNotContains(
            self.client.get("/search/?q=Private"), "Private applicant"
        )
        self.client.force_login(self.boss.user)
        self.assertEqual(self.client.get("/").context["current_count"], 2)
        self.assertNotContains(self.client.get("/search/?q=Samuel"), "Samuel</a>")
        self.client.force_login(self.emp.user)
        self.assertEqual(self.client.get("/teams/").status_code, 403)
        self.assertNotContains(self.client.get("/"), "Payroll Readiness")

    def test_chart_data(self):
        self.emp.joined = localdate()
        self.emp.save()
        page = self.client.get("/?months=24")
        self.assertEqual(len(page.context["series"]), 24)
        self.assertEqual(page.context["series"][-1]["total"], 1)
        self.assertEqual(page.context["undated"], 3)
        self.assertEqual(page.context["progress"], 100)
        self.assertEqual(self.client.get("/?months=xyz").context["months"], 12)
