"""Adapter for an installed upstream ledger, called after company and member mapping."""

from django.db import transaction
from decimal import Decimal
from .models import Line, Run
from .policy import require, log, PAY


@transaction.atomic
def import_salary(
    actor,
    run_id,
    person,
    company_id,
    employee_id,
    salary_id,
    employer,
    *,
    salary_model,
    field_model
):
    require(actor.role in PAY and actor.org_id == person.org_id)
    require(
        company_id
        and employee_id
        and actor.org.source_company == str(company_id)
        and person.source_employee == str(employee_id)
    )
    run = Run.objects.select_for_update().get(org=actor.org, pk=run_id, final=False)
    filters = dict(company_id=company_id, employee_id=employee_id, is_deleted=False)
    salary = salary_model.objects.get(pk=salary_id, **filters)
    require(salary.date.strftime("%Y-%m") == run.period)
    fields = field_model.objects.filter(salary_id=salary.pk, **filters)

    def amount(category):
        return sum(
            fields.filter(category=category).values_list("field_value", flat=True),
            Decimal(0),
        )

    gross = amount("Additions")
    deductions = amount("Deductions")
    issue = (
        ""
        if gross - deductions == salary.net_salary
        else "Net differs from the salary ledger. Reconcile additions and deductions."
    )
    row = Line.objects.create(
        run=run,
        person=person,
        gross=gross,
        deductions=deductions,
        employer=employer,
        issue=issue,
    )
    log(actor, "Imported salary " + run.period)
    return row
