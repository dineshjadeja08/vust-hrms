# Veluno HRMS · SMB edition

See [Production rollout](deploy/README.md) for migration 0009, admin authenticator enrollment, payroll requirements, backup and delivery jobs.
Local demonstration and staging toolkit. Use fictional data until your organization approves the release gates in 07-QA.md. This is an independent Django runtime with a transfer path from the upstream system. The original MIT notice is included. No old customer database, accounts, keys, proprietary assets or server credentials are bundled.

## Windows quick start

Extract the entire ZIP into a writable folder. Install Python 3.12 with the Python launcher. Double-click start.bat. Choose Y to create fictional accounts on the first run. Save the generated password from the console. Visit http://127.0.0.1:8000/ in a browser. Keep the terminal open. Initial dependency installation needs internet access.

## Manual startup from this folder

    python -m venv .venv

Activate with .venv\Scripts\activate.bat on Windows Command Prompt or source .venv/bin/activate on Linux or macOS. Then run

    python -m pip install -r requirements.txt
    python manage.py migrate
    python manage.py test
    python manage.py demo
    python manage.py runserver --noreload --settings=veluno.local

Demo runs once on an empty database. To evaluate onboarding select Create a workspace. Set VELUNO_KEY to a persistent private random value before startup to keep sessions and signed invitations valid across restarts. In local mode messages and email codes print in the terminal. Do not expose this server to a network.

## Ten-minute walkthrough

1. Sign in as anika (HR). Open People and a profile. Try a department transfer, preview its impact, then cancel. Configure holidays, monthly accrual and the attendance threshold from Settings.
2. Sign in as mira (employee). Clock in, request leave and download the prior period’s PDF payslip. Open My profile to turn on email verification. Local verification codes print to the running console.
3. Sign in as arun (manager). Review Mira’s request. Dev belongs outside Arun’s team. Check the register and record any correction with a reason. Review the assigned hiring pipeline.
4. In Hiring, compare interviewer Mira, manager Arun and HR Anika. Add a candidate, change a stage, log a communication or enter feedback. Interviewers see only their own feedback on assigned openings.
5. As Anika, open Payroll. The current demo run has three flagged lines. Use Review line to check each allowance. After reconciling the fictional amounts, clear the Issue field on each line, save and return to review. Type the displayed period to publish. Publication permanently locks the demo run. No money is transferred.
6. Save a daily report. Run python manage.py daily from the same environment and refresh Reports. The worker rechecks membership, role and plan. Schedule the command once daily on your server. It also retires old snapshots and expires past pending leave.
7. Create an organization to test the Owner role, 14-day trial, invitations and access changes. In People open another member’s job settings to assign roles. Use a separate browser session to accept the invitation.

## Release contents

- 01-audit.md, 02-components.md, 03-pages.md cover the source review, palette and target experience. The page specifications describe design goals.
- veluno/templates, static, views.py and workflows.py implement the product. Models, migrations, policy checks, tests and management commands are included.
- 06-tenancy.md covers access, billing operations and deployment. integration/README.md explains the source transfer. 07-QA.md lists verified behavior and release gates.
- dashboard.png, directory.png, hiring.png, payroll.png and mobileE.png show actual local screens.

## Operating assumptions

English, light theme by default, India time, INR, 18 annual calendar days shared across configurable categories, optional monthly accrual rounded down and one clock interval per local date. Register dates without punches count as absent on past days unless covered by leave, holidays or manual status. Configure actual workweeks and shifts before using attendance for pay. Statutory inputs require independent payroll review. No bank transfer is initiated. Subscription checkout requires a configured provider. See RELEASE.md for configuration and limits.

## SMB interface

The dashboard uses the current membership and role, with live drill-downs, approvals, account menus and organization switching. Press Ctrl K or Command K for workspace search. The menu collapses on smaller screens. The dashboard charts use native SVG, CSS and Django templates. Inter and Lucide are bundled locally with notices. No external scripts or fonts are needed at runtime.

The optional demo seeds 24 fictional employees, four open roles and a small approval queue. Twenty employee records have no usable login. Only the four documented demo accounts share the locally generated password. Existing installations retain their data. Do not run demo on an existing organization.

Use the included screenshots for internal walkthroughs. Payroll numbers and people shown are fictional. This edition keeps the earlier staging and deployment limitations. Review 07-QA.md before onboarding a paying customer.
