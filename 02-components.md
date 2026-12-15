# 02 · Component inventory
Use veluno/static/tokens.css as the light theme source. The folded indigo mark, Inter type, line icons and white cards on cool gray follow the supplied SMB dashboard reference. Indigo identifies the main action, active section and primary data series. Amber marks pending decisions. Reserve red for blocking issues. Pair every signal with text.

| Component | Contract |
|---|---|
| Shell and navigation | Skip link, active page, current organization, switch by POST, responsive navigation drawer |
| Header | Parent link, one h1, one priority action |
| Metric | Entire card links to matching records, including zero |
| Table | Header cells, named row links, narrow-screen labels |
| Form | Native controls, explicit labels, inline validation, preserve input |
| Confirmation | Native dialog, cancellation first, typed approval for payroll |
| Feedback | Status region for success and progress, alert for failure, empty state with next step |

## Metric definitions

- Headcount counts active people who have reached their start date, plus active people without a recorded date. Departments share that population.
- The 6, 12 and 24 month chart groups current staff by start date and current employment type. It excludes unknown dates. It cannot reconstruct historical departures or employment changes. See Data under the chart for the monthly totals.
- Attendance uses the current register including corrections. Present, late and half-day statuses each count as one attending person.
- Hiring totals use active openings, excluding hired and declined candidates from the pipeline.
- Payroll readiness counts current roster lines without recorded issues in the latest draft. The sum includes flagged lines. Publishing requires all payroll checks in the review view.
- Initials identify people without requiring a photo. The dashboard timeline shows only real logged events. Performance reviews and OKRs are outside this release.
