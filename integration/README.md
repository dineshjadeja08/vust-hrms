# One-company transfer

The source models are pinned conceptually to the revision in 01-audit.md. Use a private staging clone and a consistent, read-only database snapshot. Verify the company UUID and operating currency with the customer. Keep the transfer file in an access-controlled directory outside web roots. Delete it after reconciliation under the approved retention policy.

1. On the original Django installation, set COMPANY_ID to the UUID and OUTPUT to a new private JSON path. Copy export_company.py to a working folder next to manage.py. From that folder run

       python manage.py shell -c "exec(open('export_company.py').read())"

2. On Veluno create a verified operator account using python manage.py createsuperuser. This command does not grant Veluno workspace membership automatically. Use an account that is authorized to own the imported company.

       python manage.py import_company transfer.json --company UUID --name "Example Ltd" --owner operator

   This run rolls back. Review counts and resolve unmapped references before repeating with --commit. Commit creates a suspended organization. A second import of the same company is refused. Import an untouched export only. The file is trusted staging input, not a public upload format.

3. Check source IDs, names, blocked status, headcount, dates, leave days, register classifications, applicant stages and salary totals. Verify every discrepancy, including the separate owner member. A source employee keeps an inactive placeholder account. To attach a separately provisioned active account, independently verify identity and matching email and run

       python manage.py link_employee ORG_ID SOURCE_EMPLOYEE_UUID existing_username --confirm "Example Ltd"

   Do not link the same employee twice. Existing membership in the destination blocks linking. Agree the treatment of an operator owner who is also on payroll before enabling a customer. Imported roles default to Employee. Assign reporting lines and access after reconciliation.

4. Use the subscription command in 06-tenancy.md to activate only an approved staging tenant. Review every payroll draft. Historical net pay is compared with additions less deductions. Employer contribution is initially zero and always flagged. No historical run is published automatically. Reconcile eligibility with the active roster before entering amounts. Do not use imported pay as a statutory calculation.
5. Keep the original system authoritative until signed acceptance. Freeze changes for cutover. Roll back by restoring the original route and reconciling subsequent writes. This is a one-time transfer without live synchronization.

Imported scope includes employees and job labels, daily attendance statuses, leave and recorded durations, holidays, openings, applications and draft salary summaries. Source passwords, private files, old login sessions, full interview histories, custom policy engines and payment integrations are excluded. Candidate records are selected through company-specific applications. Resolve missing, blocked, duplicate or unsupported source records in staging.

## Synthetic test

In a separate development environment install the project requirements plus model-bakery, django-phonenumber-field and phonenumbers. Obtain the source revision from 01-audit.md. Run python integration/roundtrip.py PATH_TO_UPSTREAM new-sample.json. The script creates in-memory source models and reports a company UUID. Use the import command above against a disposable Veluno database with that UUID. Expect one transferred employee plus the operator, one attendance status, one leave record, one candidate and one draft pay line with net 90.00. The second company must stay out.
