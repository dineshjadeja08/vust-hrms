"""Synthetic source-side test. Run outside either project with upstream folder and new output path."""

import sys, os, runpy, json
from pathlib import Path
from datetime import date

sys.path.insert(0, str(Path(sys.argv[1]).resolve()))
import django
from django.conf import settings

labels = ["main", "employee", "candidate", "job", "payroll"]
settings.configure(
    SECRET_KEY="local-fixture",
    INSTALLED_APPS=["django.contrib.auth", "django.contrib.contenttypes"]
    + ["apps." + a for a in labels],
    DATABASES={"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"}},
    MIGRATION_MODULES={a: None for a in labels},
)
django.setup()
from django.core.management import call_command

call_command("migrate", run_syncdb=True, verbosity=0, skip_checks=True)
from model_bakery import baker
from model_bakery.generators import add
from phonenumber_field.modelfields import PhoneNumberField

add(PhoneNumberField, lambda: "+14155552671")
user = baker.make("auth.User")


def make(label, **kw):
    if "creator" in [f.name for f in django.apps.apps.get_model(label)._meta.fields]:
        kw.update(creator=user, updator=user)
    return baker.make(label, **kw)


org = make("main.Company")
dept = make("employee.Department", company=org, name="Finance")
role = make("employee.Designation", company=org, department=dept, name="Analyst")
emp = make(
    "employee.Employee",
    company=org,
    department=dept,
    designation=role,
    firstname="Maya",
    lastname="Fern",
    email="maya@example.org",
)
other = make("main.Company")
make(
    "employee.Employee",
    company=other,
    department=dept,
    designation=role,
    firstname="OtherTenant",
)
day = date(2026, 1, 7)
make(
    "employee.AttendanceRegister", company=org, employee=emp, date=day, status="present"
)
make(
    "employee.Leave",
    company=org,
    employee=emp,
    startdate=day,
    enddate=day,
    leave_days=1,
    leavetype=make("employee.LeaveType", company=org, name="Annual"),
)
salary = make("payroll.Salary", company=org, employee=emp, date=day, net_salary=90)
for category, value in [("Additions", 100), ("Deductions", 10)]:
    make(
        "payroll.SalaryDynamicField",
        company=org,
        employee=emp,
        salary=salary,
        category=category,
        field_value=value,
    )
job = make("job.Job", company=org, status="Open", job_title="Analyst")
candidate = make(
    "candidate.Candidate", first_name="Anne", last_name="Lee", email="anne@example.org"
)
make(
    "job.JobApplicant",
    company=org,
    job=job,
    candidate=candidate,
    hiring_status="Applicant",
)
os.environ.update(COMPANY_ID=str(org.pk), OUTPUT=sys.argv[2])
runpy.run_path(str(Path(__file__).with_name("export_company.py")))
data = json.loads(Path(sys.argv[2]).read_text())
assert len(data["employees"]) == 1 and data["employees"][0]["firstname"] == "Maya"
print(org.pk)
