from django.test import TestCase, override_settings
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

    def test_suite_pages(self):
        for path in (
            "/calendar/",
            "/structure/",
            "/goals/",
            "/expenses/",
            "/support/",
            "/imports/",
            "/shifts/",
            "/analytics/",
            "/preferences/",
            "/assistant/",
            "/onboarding/",
            "/components/1/",
            "/notices/",
            "/feed/",
            "/worker.js",
            "/health/ready/",
        ):
            self.assertEqual(self.client.get(path).status_code, 200, path)
        self.client.logout()
        self.assertContains(self.client.get("/"), "14-day trial")

    def test_expenses_scoped(self):
        from .models import Expense, Notice

        self.client.force_login(self.emp.user)
        self.client.post(
            "/expenses/", dict(day=localdate(), purpose="Fare", amount=350)
        )
        e = Expense.objects.get()
        path = f"/expenses/{e.pk}/"
        self.assertEqual(self.client.post(path, {"state": "Approved"}).status_code, 403)
        self.client.force_login(self.boss.user)
        self.assertEqual(self.client.post(path, {"state": "Approved"}).status_code, 302)
        self.assertEqual(self.client.post(path, {"state": "Approved"}).status_code, 404)
        self.assertEqual(Notice.objects.get().person, self.emp)
        self.assertEqual(self.client.get("/feed/").json()["count"], 0)

    def test_goals_and_shifts(self):
        from .models import Goal, Shift

        self.client.force_login(self.emp.user)
        self.client.post(
            "/goals/",
            dict(objective="Delivery", result="Two launches", due=localdate()),
        )
        g = Goal.objects.get()
        self.client.force_login(self.boss.user)
        self.client.post(f"/goals/{g.pk}/", {"review": "On track"})
        self.assertEqual(Goal.objects.get().review, "On track")
        for person in [self.emp, self.peer, self.other]:
            self.client.post(
                "/shifts/",
                {
                    "person": person.pk,
                    "day": localdate(),
                    "start": "09:00",
                    "end": "17:00",
                },
            )
        self.assertEqual(Shift.objects.get().person, self.emp)

    def test_pdf_components(self):
        from .models import Line

        line = Line.objects.get(person=self.emp)
        values = dict(
            gross="20000",
            pf_base=10000,
            esi_base=20000,
            pf_rate=12,
            employer_rate=12,
            esi_rate="0.75",
            company_esi="3.25",
            tds=20,
            pt=80,
            other=0,
            additional=0,
            reference="Synthetic",
            verified="on",
        )
        self.assertEqual(
            self.client.post(f"/components/{line.pk}/", values).status_code, 302
        )
        line.refresh_from_db()
        self.assertEqual(line.net, 18550)
        self.assertEqual(line.employer, 1850)
        self.client.get("/payroll/1/")
        self.client.post("/payroll/1/", {"confirm": self.period_run.period})
        self.client.force_login(self.emp.user)
        res = self.client.get(f"/slip/{line.pk}/")
        self.assertEqual(res["Content-Type"], "application/pdf")
        self.assertTrue(res.content.startswith(b"%PDF"))
        self.assertEqual(self.client.get(f"/components/{line.pk}/").status_code, 403)

    def test_operator_access(self):
        self.assertEqual(self.client.get("/platform/").status_code, 403)
        u = User.objects.create_superuser(username="platform")
        self.client.force_login(u)
        self.assertContains(self.client.get("/platform/"), "Platform operations")
        path = "/platform/"
        self.assertEqual(
            self.client.post(
                path, dict(org=self.a.pk, confirm="B", action="suspend")
            ).status_code,
            403,
        )
        self.client.post(path, dict(org=self.a.pk, confirm="A", action="suspend"))
        self.a.refresh_from_db()
        self.assertTrue(self.a.suspended_by_operator)

    def test_gps_optional(self):
        from .models import Punch

        self.client.post(
            "/time/",
            dict(action="start", latitude="13.04157", longitude="80.2301", accuracy=10),
        )
        self.assertEqual(Punch.objects.get().coordinates["latitude"], 13.0416)
        self.client.force_login(self.other.user)
        self.assertNotContains(self.client.get("/time/"), "13.0416")

    def test_xlsx_preview(self):
        from openpyxl import load_workbook
        from io import BytesIO
        from django.core.files.uploadedfile import SimpleUploadedFile

        wb = load_workbook(BytesIO(self.client.get("/imports/?template=1").content))
        wb.active.append(["Jane", "Roy", "jr@example.org", "Ops", "Lead", "Goa"])
        buf = BytesIO()
        wb.save(buf)
        self.assertContains(
            self.client.post(
                "/imports/", {"sheet": SimpleUploadedFile("x.xlsx", buf.getvalue())}
            ),
            "Jane",
        )
        self.assertFalse(Member.objects.filter(user__email="jr@example.org").exists())
        self.client.post("/imports/", {"confirm": "A"})
        self.assertFalse(
            Member.objects.get(user__email="jr@example.org").user.is_active
        )
        self.client.force_login(self.boss.user)
        self.assertEqual(self.client.get("/imports/").status_code, 403)

    def test_razorpay_subscription(self):
        from unittest.mock import patch
        from .models import Payment, Subscription
        import os, hmac, hashlib, json, time

        self.hr.role = "Owner"
        self.hr.save()
        with patch.dict(
            os.environ,
            {
                "RAZORPAY_WEBHOOK_SECRET": "sample",
                "RAZORPAY_KEY_ID": "fixture",
                "RAZORPAY_KEY_SECRET": "fixture",
                "RAZORPAY_GROWTH_MONTHLY": "plan_fixture",
            },
        ), patch("veluno.business.requests.post") as provider:
            provider.return_value.json.return_value = {
                "short_url": "https://rzp.io/i/example",
                "id": "sub_fixture",
            }
            self.assertEqual(
                self.client.post(
                    "/billing/1/", {"plan": "Growth", "interval": "monthly"}
                ).status_code,
                302,
            )
            self.assertEqual(Subscription.objects.get().org, self.a)
            now = int(time.time())
            data = dict(
                event="subscription.charged",
                created_at=now,
                payload={
                    "subscription": {
                        "entity": {"id": "sub_fixture", "current_end": now + 86400 * 30}
                    },
                    "payment": {
                        "entity": {
                            "amount": 249900,
                            "id": "pay_fixture",
                            "status": "captured",
                            "currency": "INR",
                        }
                    },
                },
            )

            def deliver(eid):
                body = json.dumps(data).encode()
                return self.client.post(
                    "/events/razorpay/",
                    body,
                    content_type="application/json",
                    HTTP_X_RAZORPAY_EVENT_ID=eid,
                    HTTP_X_RAZORPAY_SIGNATURE=hmac.new(
                        b"sample", body, hashlib.sha256
                    ).hexdigest(),
                )

            self.assertEqual(deliver("1").status_code, 204)
            self.assertEqual(deliver("1").status_code, 204)
            self.assertEqual(Payment.objects.count(), 1)
            data.update(event="subscription.halted", created_at=now - 10)
            deliver("old")
            self.a.refresh_from_db()
            self.assertEqual(self.a.state, "active")
            self.assertEqual(self.a.seats, 50)
            data.update(event="subscription.pending", created_at=now + 1)
            self.assertEqual(deliver("pending").status_code, 204)
            self.assertContains(self.client.get("/billing/1/"), "Renewal failed")
            data.update(event="subscription.halted", created_at=now + 2)
            self.assertEqual(deliver("halted").status_code, 204)
            self.a.refresh_from_db()
            self.assertEqual(self.a.state, "suspended")
            data.update(event="subscription.charged", created_at=now + 3)
            data["payload"]["payment"]["entity"]["id"] = "pay_renew"
            data["payload"]["subscription"]["entity"]["current_end"] = now + 86400 * 60
            self.assertEqual(deliver("renew").status_code, 204)
            self.a.refresh_from_db()
            self.assertEqual(self.a.state, "active")
            self.assertEqual(Payment.objects.count(), 2)
            self.assertEqual(self.client.get("/billing/2/").status_code, 404)

    def test_ai_fallback(self):
        from unittest.mock import patch
        import os

        with patch.dict(os.environ, {"VELUNO_AI_MODEL": ""}):
            self.assertContains(
                self.client.post("/assistant/", {"topic": "leave"}), "Open Leave"
            )

    def test_terminal_import(self):
        from tempfile import TemporaryDirectory
        from pathlib import Path
        from django.core.management import call_command
        from .models import Punch

        with TemporaryDirectory() as folder:
            file = Path(folder) / "clock.csv"
            file.write_text(
                f"member_id,arrival,departure\n{self.emp.pk},2026-04-01T09:00:00+05:30,2026-04-01T18:00:00+05:30\n"
            )
            args = ["device_import", str(self.a.pk), str(self.hr.user_id), str(file)]
            call_command(*args)
            self.assertFalse(Punch.objects.exists())
            call_command(*args, commit=True)
            call_command(*args, commit=True)
            self.assertEqual(Punch.objects.get().person, self.emp)

    def test_whatsapp(self):
        from unittest.mock import patch
        from django.core.management import call_command
        from .policy import notify
        from .models import Notice
        import os

        self.emp.preferences = {"phone": "+919000000000", "consent": True}
        self.emp.save()
        notify(self.emp, "Alert", "Private details")
        with patch.dict(
            os.environ,
            {
                "WHATSAPP_VERSION": "v1",
                "WHATSAPP_NUMBER_ID": "123",
                "WHATSAPP_TOKEN": "example",
                "WHATSAPP_TEMPLATE": "notification",
            },
        ), patch("requests.post") as send:
            call_command("whatsapp", send=True)
            call_command("whatsapp", send=True)
            self.assertEqual(send.call_count, 1)
            self.assertNotIn("Private details", str(send.call_args))
            self.assertEqual(Notice.objects.get().delivery, "accepted")

    def test_ai_topic(self):
        from unittest.mock import patch
        import os

        with patch.dict(
            os.environ, {"OPENAI_API_KEY": "sample", "VELUNO_AI_MODEL": "model"}
        ), patch("requests.post") as api:
            api.return_value.json.return_value = {
                "output": [
                    {
                        "content": [
                            {"type": "output_text", "text": "Example explanation"}
                        ]
                    }
                ]
            }
            self.assertContains(
                self.client.post("/assistant/", {"topic": "time"}),
                "Example explanation",
            )
            self.assertNotIn("Helen", str(api.call_args))
            self.assertEqual(
                self.client.post("/assistant/", {"topic": "unrecognized"}).status_code,
                403,
            )

    def test_activate_imported(self):
        from django.core import mail

        known = Member.objects.create(
            org=self.a,
            user=User.objects.create(
                username="placeholder",
                email="newperson@example.org",
                first_name="Maya",
                is_active=False,
            ),
            role="Employee",
            source_employee="xlsx-test",
        )
        self.client.post("/settings/", {"invite": known.user.email})
        path = mail.outbox[-1].body.split()[-1]
        self.client.logout()
        self.client.post(
            path,
            {
                "username": "newperson",
                "password1": "Test-join-2222",
                "password2": "Test-join-2222",
            },
        )
        known.refresh_from_db()
        self.assertEqual(known.user.username, "newperson")
        self.assertEqual(known.user.first_name, "Maya")

    def test_register_download_boundaries(self):
        data = self.client.get("/people/?csv=1")
        self.assertContains(data, "Ellie")
        self.assertNotContains(data, "Outsider")
        self.assertEqual(
            self.client.post(
                "/people/", {"csv": 1, "member": [self.other.pk, self.emp.pk]}
            ).status_code,
            403,
        )
        self.client.force_login(self.boss.user)
        self.assertEqual(self.client.get("/people/?csv=1").status_code, 403)

    def test_payroll_review_exports(self):
        path = f"/payroll/{self.period_run.pk}/?file="
        self.assertTrue(self.client.get(path + "pdf").content.startswith(b"%PDF"))
        self.assertContains(self.client.get(path + "csv"), "Ellie")
        self.assertNotContains(self.client.get(path + "csv"), "Outsider")
        self.client.force_login(self.emp.user)
        for suffix in ("csv", "pdf"):
            self.assertIn(self.client.get(path + suffix).status_code, [403, 404])

    @override_settings(ADMIN_MFA=True)
    def test_admin_authenticator(self):
        import re, pyotp
        from django.core import mail
        from .models import Authenticator

        self.hr.user.email = "hr@example.org"
        self.hr.user.save()
        self.assertEqual(self.client.get("/people/").url, "/authenticator/")
        self.assertEqual(self.client.post("/authenticator/").url, "/verify/")
        code = re.search(r"\d{6}", mail.outbox[-1].body)[0]
        self.client.post("/verify/", {"code": code})
        seed = self.client.get("/authenticator/").context["seed"]
        otp = pyotp.TOTP(seed).now()
        self.assertEqual(
            self.client.post("/authenticator/", {"code": otp}).status_code, 302
        )
        self.assertNotIn(seed.encode(), bytes(Authenticator.objects.get().secret))
        self.assertEqual(self.client.get("/people/").status_code, 200)
        self.client.logout()
        self.client.force_login(self.hr.user)
        self.assertContains(
            self.client.post("/authenticator/", {"code": otp}), "fresh code"
        )
        self.assertEqual(self.client.get("/people/").url, "/authenticator/")
        self.client.force_login(self.emp.user)
        self.assertEqual(self.client.get("/people/").status_code, 200)

    def test_limit(self):
        from veluno.guard import exceeded
        from unittest.mock import patch

        with patch("veluno.guard.time.time", return_value=600):
            self.assertFalse(exceeded("sample", 1))
            self.assertTrue(exceeded("sample", 1))
        with patch("veluno.guard.time.time", return_value=1200):
            self.assertFalse(exceeded("sample", 1))

    @override_settings(STRICT_PAYROLL=True)
    def test_checked_salary(self):
        path = f"/payroll/{self.period_run.pk}/"
        self.assertContains(self.client.get(path), "Review India components")
        self.assertEqual(
            self.client.post(path, {"confirm": self.period_run.period}).status_code, 403
        )
        values = dict(
            gross=100,
            basic=80,
            hra=20,
            variable=0,
            allowances=0,
            pf_base=0,
            esi_base=0,
            pf_rate=0,
            employer_rate=0,
            esi_rate=0,
            company_esi=0,
            tds=8,
            pt=2,
            other=0,
            additional=0,
            reference="Reviewed",
            verified="on",
        )
        for line in Line.objects.all():
            url = f"/components/{line.pk}/"
            self.assertContains(
                self.client.post(url, {**values, "basic": 90}), "add up to gross"
            )
            self.assertEqual(self.client.post(url, values).status_code, 302)
            line.refresh_from_db()
            self.assertFalse(line.problem)
            line.gross += 1
            self.assertTrue(line.problem)
        self.assertContains(
            self.client.get(path + "?file=statutory"), "Professional tax"
        )
        self.assertNotContains(self.client.get(path + "?file=statutory"), "Outsider")
        self.client.get(path)
        self.assertEqual(
            self.client.post(path, {"confirm": self.period_run.period}).status_code, 302
        )
        self.client.force_login(self.emp.user)
        self.assertEqual(self.client.get(path + "?file=statutory").status_code, 403)

    def test_invoice_boundary(self):
        from .models import Subscription, Payment, Invoice
        import hashlib

        sub = Subscription.objects.create(
            org=self.a, external="sub_demo", plan="Starter"
        )
        pay = Payment.objects.create(subscription=sub, external="pay_demo", paise=99900)
        doc = b"%PDF-demo"
        Invoice.objects.create(
            payment=pay,
            number="A1",
            document=doc,
            checksum=hashlib.sha256(doc).hexdigest(),
        )
        path = f"/billing/{self.a.pk}/invoice/{pay.pk}/"
        self.assertEqual(self.client.get(path).status_code, 404)
        self.hr.role = "Owner"
        self.hr.save()
        self.assertContains(self.client.get("/billing/1/"), "GST invoice")
        self.assertEqual(self.client.get(path).content, doc)
        self.other.role = "Owner"
        self.other.save()
        self.client.force_login(self.other.user)
        self.assertEqual(self.client.get(path).status_code, 404)
        self.assertEqual(
            self.client.get(path.replace("/billing/1/", "/billing/2/")).status_code, 404
        )

    @override_settings(QUEUE_NOTICES=True)
    def test_retry_revocation(self):
        from .policy import notify
        from .models import Notice
        from django.core.management import call_command
        from unittest.mock import patch

        self.emp.user.email = "notify@example.org"
        self.emp.user.save()
        notify(self.emp, "Alert", "Private")
        with patch(
            "veluno.management.commands.deliver.send_mail", side_effect=OSError
        ) as send:
            call_command("deliver", "--send")
            item = Notice.objects.get()
            self.assertEqual(item.attempts, 1)
            self.assertEqual(item.mail_state, "pending")
            item.retry_at = None
            item.save()
            self.emp.status = "Inactive"
            self.emp.save()
            call_command("deliver", "--send")
            item.refresh_from_db()
            self.assertEqual(item.mail_state, "off")
            self.assertEqual(send.call_count, 1)

    @override_settings(QUEUE_NOTICES=True)
    def test_daily_deduplication(self):
        from django.core.management import call_command
        from .models import Notice

        self.a.expires = localdate()
        self.a.save()
        self.hr.role = "Owner"
        self.hr.save()
        call_command("daily")
        call_command("daily")
        self.assertEqual(Notice.objects.filter(person=self.hr).count(), 1)

    def test_ai_chat(self):
        import os
        from django.test import Client
        from unittest.mock import patch, Mock

        self.assertEqual(Client().post("/ai-chat/").status_code, 302)
        self.client.force_login(self.emp.user)
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("GROQ_API_KEY", None)
            res = self.client.post(
                "/ai-chat/",
                data='{"message":"What is my leave balance?"}',
                content_type="application/json",
            )
            self.assertEqual(res.status_code, 200)
            self.assertFalse(res.json()["configured"])
        mock_res = Mock()
        mock_res.json.return_value = {
            "choices": [{"message": {"content": "You have 18 leave days available."}}]
        }
        mock_res.raise_for_status.return_value = None
        with (
            patch.dict(os.environ, {"GROQ_API_KEY": "gsk_test_key"}),
            patch("veluno.views.requests.post", return_value=mock_res) as post,
        ):
            res = self.client.post(
                "/ai-chat/",
                data='{"message":"Leave balance?"}',
                content_type="application/json",
            )
            self.assertEqual(res.status_code, 200)
            self.assertTrue(res.json()["configured"])
            self.assertIn("18 leave days", res.json()["reply"])
            self.assertEqual(post.call_count, 1)

    def test_legal_pages(self):
        self.assertContains(self.client.get("/privacy/"), "Privacy Policy")
        self.assertContains(self.client.get("/terms/"), "Terms of Service")
        self.assertContains(self.client.get("/about/"), "About Veluno HRMS")

    def test_bank_transfer_export_and_ai_rate_limit(self):
        from django.core.cache import cache

        self.client.force_login(self.hr.user)
        run = Run.objects.create(org=self.a, period="2026-12")
        Line.objects.create(run=run, person=self.emp, gross=52000, deductions=4000, employer=1800)
        res = self.client.get(f"/payroll/{run.pk}/?file=bank")
        self.assertEqual(res.status_code, 200)
        self.assertContains(res, "Net Pay (INR)")
        self.assertContains(res, "48000.00")

        cache.set(f"ai_chat:{self.hr.user_id}", 20, 60)
        limited = self.client.post(
            "/ai-chat/",
            data='{"message":"hi"}',
            content_type="application/json",
        )
        self.assertEqual(limited.status_code, 429)
        cache.delete(f"ai_chat:{self.hr.user_id}")

    @override_settings(ADMIN_MFA=True)
    def test_optional_2fa_skip_and_settings(self):
        from .models import Authenticator

        self.hr.user.email = "hr-skip@example.org"
        self.hr.user.save()
        self.client.force_login(self.hr.user)
        self.assertEqual(self.client.get("/people/").url, "/authenticator/")
        res = self.client.post("/authenticator/", {"skip": "1"})
        self.assertEqual(res.status_code, 302)
        self.assertEqual(res.url, "/")
        self.assertEqual(self.client.get("/people/").status_code, 200)
        self.assertEqual(self.client.get("/settings/").status_code, 200)
        enable = self.client.post("/settings/", {"enable_2fa": "1"})
        self.assertEqual(enable.url, "/authenticator/")
        self.client.post("/authenticator/", {"skip": "1"})
        Authenticator.objects.create(user=self.hr.user, secret=b"x", step=1)
        disable = self.client.post("/settings/", {"disable_2fa": "1"})
        self.assertEqual(disable.url, "/settings/")
        self.assertFalse(Authenticator.objects.filter(user=self.hr.user).exists())

    def test_html_emails(self):
        from django.core import mail

        mail.outbox.clear()
        self.client.force_login(self.hr.user)
        self.client.post("/settings/", {"invite": "invitee@example.org"})
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(len(mail.outbox[0].alternatives), 1)
        html, mime = mail.outbox[0].alternatives[0]
        self.assertEqual(mime, "text/html")
        self.assertIn("Accept invitation", html)
        self.assertIn("VELUNO", html)

        mail.outbox.clear()
        self.hr.user.email = "reset@example.org"
        self.hr.user.save()
        self.client.post("/accounts/password_reset/", {"email": "reset@example.org"})
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(len(mail.outbox[0].alternatives), 1)
        self.assertIn("Reset your password", mail.outbox[0].alternatives[0][0])
