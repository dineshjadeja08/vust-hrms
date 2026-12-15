# Organization boundaries and operations

Every signed-in workflow resolves the active user membership. A shared login can switch between organizations through a POST. A stale workspace identifier from a previously open form is rejected. Roles apply to the current membership. Active employee directories, approvals, document access, export jobs and pay lines have separate scope checks.

| Role | Access |
|---|---|
| Owner | Organization setup, roles, subscription link, HR operations and payroll |
| HR Admin | Organization directory, job editing for non-admins, approvals, payroll, hiring, reports when enabled and setup |
| Payroll Admin | Own people record and time, organization payroll preparation, review and publishing |
| Manager | Self and direct reports, team decisions and corrections |
| Employee | Own profile, time, leave, documents and published slips |

Recruiters see all openings within the organization. An assigned hiring manager can advance candidates and view notes. An assigned interviewer can read résumés and add personal feedback. Managers cannot approve their own requests. Optional assigned-manager routing narrows the approval queue. HR can publish payroll in the current configuration. The same person can prepare and publish. Introduce separate approvers if required by the customer.

## Plans

New workspaces receive a provisional 14-day trial with ten seats. Operators apply independently confirmed billing changes. Starter disables exports after trial. Growth and Business enable them. The operator supplies the contracted seat count. A downgrade leaves existing users in place and prevents new invitations or acceptance above the cap.

    python manage.py subscription 7 --confirm "Example Ltd" --plan Growth --state active --seats 30 --until 2027-01-31 --portal https://billing.example.org/login

Use a real provider-hosted sign-in page with independent customer authentication. Never store a bearer link in the portal field. Owner access is available from Settings or the blocked page. Leaving out --portal or --until clears that setting. Supported states are trial, active, suspended and expired. No automatic checkout, payment capture, refunds or provider reconciliation is connected. Require operator review until provider integration is tested.

## Deployment checklist

Use a separate virtual environment and requirements-server.txt. Set DJANGO_SETTINGS_MODULE=veluno.production, VELUNO_KEY, VELUNO_HOSTS (comma-separated hostnames), PGHOST, PGPORT, PGDATABASE, PGUSER, PGPASSWORD, SMTP_HOST, SMTP_PORT, SMTP_USER, SMTP_PASSWORD and VELUNO_FROM. Configure trusted PostgreSQL CA certificates. Use TLS at the server boundary and validate forwarded protocol handling. Confirm HSTS settings suit every subdomain before rollout. Run migrate, collectstatic, check --deploy and the daily job under the same settings. Serve collected static assets and run gunicorn veluno.wsgi:application behind the configured gateway.

Reports download as JSON. Scheduled snapshots are private to their creator and expire through daily. Payroll, employee files, audit history and backups need separate organization-specific retention rules. Document downloads check the caller’s access every time. Files are stored as database blobs and require additional scanning and backup controls for production.

See integration/README.md for staged transfer. The application uses scoped queries. Database-level tenant policies and concurrency testing on PostgreSQL are pending. Never expose Django debug mode, local console mail or the demo database to customers.
