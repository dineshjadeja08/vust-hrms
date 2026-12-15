# Veluno SMB staging guide

Start with README.md and use synthetic data. The welcome page links to signup and sign-in. Existing deployments should back up the database and test migrations on a copy before upgrading. The new layout uses the supplied wordmark and the shared CSS tokens. Profile initials appear until users upload photos.

## Walkthrough

- People supports saved employee details, status tabs, sorting, pagination, CSV selection and team changes. Download the XLSX template before importing. Use at most 500 rows and 2 MB. Invite imported employees from their profiles to activate logins.
- Hiring supports a board, list and analytics. Use the candidate page for keyboard stage changes. Dragging between lanes is optional.
- In Payroll compare the register with the PDF preview before publishing. Resolve each exception and verify the pay period. CSV exports and previews require export access. Check PF and ESI inputs with your payroll specialist. Compute PT and TDS separately. Overtime display does not authorize overtime pay. Review non-Latin names in generated PDFs before use. No statutory filing or payment settlement is included.
- Check shifts, attendance, approved leave and expense decisions independently before payroll. GPS is optional at clock-in. Confirm employee consent and define location retention before enabling it. Expense approval records a decision only.
- Create a separate operator with python manage.py createsuperuser. Sign in and visit /platform/ directly. Restrict this cross-company console to trusted platform staff. Customer Owners use their own billing page.

## Deployment

Follow 06-tenancy.md. The Docker image listens on port 8000 and collects static assets at startup. Run python manage.py migrate as a separate deployment step. Set VELUNO_TRUST_PROXY=1 only behind a gateway that replaces incoming forwarded protocol headers. Configure the database CA for verify-full. Keep environment secrets outside source control. Schedule python manage.py daily. Validate backups and restore procedures before inviting customers.

## Optional integrations

- Razorpay requires RAZORPAY_KEY_ID, RAZORPAY_KEY_SECRET and RAZORPAY_WEBHOOK_SECRET. Configure plan IDs via RAZORPAY_STARTER_MONTHLY and RAZORPAY_STARTER_ANNUAL, repeating for GROWTH and PROFESSIONAL. Create matching INR plans before testing. Point signed subscription events to /events/razorpay/. Test successful charges, duplicates, failed payments, suspension, cancellation and renewal in provider test mode. Reconcile manually before live activation. Handle refunds, tax and proration with the provider.
- Run python manage.py device_import ORG_ID ACTOR_USER_ID punches.csv to validate member_id,arrival,departure rows with timezone-aware ISO timestamps on the same local day. Add --commit to persist. The importer reads attendance records only. Device drivers and biometric matching remain external.
- Run python manage.py whatsapp for a dry run. Set WHATSAPP_VERSION, WHATSAPP_NUMBER_ID, WHATSAPP_TOKEN, WHATSAPP_TEMPLATE and optionally WHATSAPP_LANGUAGE. Use an approved generic template with no arguments and obtain opt-in. Only use --send after delivery testing.
- The policy assistant uses local answers by default. Review the policy facts and data-processing terms before setting OPENAI_API_KEY and VELUNO_AI_MODEL to enable remote responses. Verify answers against approved policy.

## Release gates

See 07-QA.md. Automated checks do not certify accessibility, statutory accuracy or production security. Test actual provider accounts, translated names, mobile devices, parallel writes, tenant recovery, Windows startup and the container in your staging environment. Never publish a demo database or local email log.
