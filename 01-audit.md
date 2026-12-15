# 01 · Product audit
Static source review of [upstream](https://github.com/sevendyne/sevendyne_hrms/tree/7c50d37eae0e2efb35002e65b43b122a8d6ea3f5). No employee interviews or live usability measurements.

1. templates/base/base_employee.html and base_hrms_admin.html split the shell by audience. Employee metadata, favicon and plugin styles bind the experience to the supplier. Use a shared shell, explicit organization context and one focus order.
2. templates/dashboard/admin-dashboard.html foregrounds client and recruitment totals. Keep linked totals but put pending decisions first. Success means a manager can reach the relevant queue in one action.
3. config/urls.py sends the root to the public job portal. Separate workforce sign-in from job discovery. Keep users with several memberships oriented by naming the organization on every decision.
4. apps/payroll/views.py payslip already filters by company and separates additions from deductions. Preserve the salary ledger. Salary alone lacks a run approval state. Reconcile each amount and block incomplete runs before offering finalization.
5. apps/employee/views.py separates holiday administration from employee views. Show the same policy and excluded dates at request time to reduce surprises.
6. Company fields and role checks are useful foundations. Neither proves isolation across teams, exports or queued work. Require migration reconciliation and independent regression tests before cutover.
