"""Run inside the legacy Django shell against a staging copy."""

from django.core import serializers
from django.apps import apps
from django.db import transaction
from pathlib import Path
import os, json
from decimal import Decimal
from django.core.serializers.json import DjangoJSONEncoder


@transaction.atomic
def extract(company, path):
    def select(label, fields, **filters):
        rows = apps.get_model(label).objects.filter(is_deleted=False, **filters)
        return list(rows.values("pk", *fields.split()))

    def tenant(label, fields):
        return select(label, fields, company_id=company)

    data = dict(company=str(company))
    data["employees"] = tenant(
        "employee.Employee",
        "firstname lastname email department__name designation__name joindate is_blocked department__company_id designation__company_id",
    )
    for emp in data["employees"]:
        for field in ["department__company_id", "designation__company_id"]:
            if emp[field] and str(emp[field]) != str(company):
                raise ValueError("Check employee mapping")
    data["leave"] = tenant(
        "employee.Leave",
        "employee_id startdate enddate leave_days status leavetype__name leavetype__company_id",
    )
    data["attendance"] = tenant(
        "employee.AttendanceRegister", "employee_id date status"
    )
    data["holidays"] = tenant("employee.Holiday", "name date")
    data["jobs"] = tenant("job.Job", "job_title status")
    data["applications"] = tenant(
        "job.JobApplicant", "job_id candidate_id hiring_status is_blocked"
    )
    ids = [x["candidate_id"] for x in data["applications"] if not x["is_blocked"]]
    data["candidates"] = select(
        "candidate.Candidate",
        "first_name last_name email",
        pk__in=ids,
        is_blocked=False,
    )
    data["salary"] = tenant("payroll.Salary", "employee_id date net_salary")
    data["components"] = tenant(
        "payroll.SalaryDynamicField", "employee_id salary_id category field_value"
    )
    with Path(path).open("x", encoding="utf8") as stream:
        json.dump(data, stream, cls=DjangoJSONEncoder)


extract(os.environ["COMPANY_ID"], os.environ["OUTPUT"])
