# SkillsGate User Guide (fictional)

SkillsGate is a **fictional** system for scheduling CDL skills tests and recording their results, written for a GBUS 562 capstone. It does not describe any real product. Business rule defaults are invented for this project.

Every user story must address these ten touchpoints, using only the names in this guide:
roles, permissions, screens, fields, workflows, reports, web services, business rules, notifications, and event logging.

---

## 1. Roles

| Role | Who it is | Key limits |
|---|---|---|
| Admin | Program staff with oversight of all users, organizations, and records | Can see everything. Can create, update, and cancel tests for any examiner, like a scheduler. Cannot own a skills test or an audit. Only role that manages organizations, users, and jurisdiction settings. |
| Scheduler | Office staff who book tests for examiners in their organization | Cannot own a skills test. Can create, update, and cancel tests for examiners in their own organization. |
| Examiner | Administers skills tests | Owns skills tests. Can schedule tests for themselves. Can enter results for their own tests, or for another examiner in their organization (for example, when that examiner is out sick). |
| Auditor | Reviews examiners and organizations | Can flag a test for audit and create a stand-alone audit from it, at the examiner level or the organization level. Owns audits. Cannot own a skills test. |

Every user belongs to one organization. Every organization belongs to one jurisdiction (state).

## 2. Permissions

| Permission | Admin | Scheduler | Examiner | Auditor |
|---|---|---|---|---|
| View Calendar | All organizations | Own organization | Own organization | All organizations |
| Search Applicants | Yes | Yes | Yes | Yes |
| Create Applicant | Yes | Yes | Yes | No |
| Edit Applicant | Yes | Yes | Yes | No |
| Import Applicant from ASWS | Yes | Yes | Yes | No |
| Own Skills Test | No | No | Yes | No |
| Schedule Test for Self | No | No | Yes | No |
| Schedule Test for Organization Examiner | Any organization | Own organization | No | No |
| Update or Cancel Test | Any organization | Own organization | Own tests | No |
| Enter Test Results | No | No | Own tests and own organization's examiners | No |
| Flag Test for Audit | No | No | No | Yes |
| Create Audit | No | No | No | Yes |
| View Audits | Yes | No | No | Yes |
| Run Reports | All organizations | Own organization | Own organization | All organizations |
| View Event Log | Yes | No | No | No |
| Manage Users | Yes | No | No | No |
| Manage Organizations | Yes | No | No | No |
| Manage Jurisdiction Settings | Yes | No | No | No |

An applicant imported from ASWS cannot be edited in SkillsGate; changes must come from the state system.

## 3. Screens and fields

**Calendar** — Shows every test schedule by day, week, or month, and marks tests that have results. Filters: Organization, Examiner, Schedule Status, Audit Flag. Opens Applicant Search, Test Schedule, and Test Result Entry.

**Applicant Search** — Last Name, First Name, Date of Birth, License Number, Issuing State. Searches SkillsGate first, then offers an ASWS lookup.

**Applicant Profile** — Applicant ID, First Name, Last Name, Date of Birth, License Number, Issuing State, Applicant Source (Manual or ASWS). Read-only when Applicant Source is ASWS.

**Test Schedule** — Schedule ID, Applicant ID, Examiner, Organization, Test Date, Start Time, End Time, Test Site, License Class (A, B, C), Transmission (Automatic, Manual), Endorsements, Air Brakes (Yes, No), Schedule Status (Scheduled, Completed, Cancelled), Audit Flag, Cancellation Reason.

**Test Result Entry** — Schedule ID, Pre-Trip Result, Basic Control Result, On-Road Result, Overall Result (Pass, Fail, Incomplete), Class Tested, Transmission Tested, Endorsements Tested, Air Brakes Tested, Examiner Comments, Results Entered By, Results Entered Date.

**Audit** — Audit ID, Audit Level (Examiner, Organization), Audited Examiner, Audited Organization, Source Schedule ID, Audit Date, Audit Findings, Audit Status (Open, Closed), Audit Owner.

**User Management** — User ID, Name, Email, Role, Organization, Account Status (Active, Locked, Inactive).

**Organization Management** — Organization ID, Organization Name, Organization Type (State, Third-Party), Jurisdiction, Organization Status.

**Reports** — Report Name, Report Start Date, Report End Date, Organization, Examiner, Output Format (PDF, CSV).

**Event Log** — Event Type, User ID, Timestamp, Record ID, Event Details. Filters by date range, user, and event type.

**Jurisdiction Settings** — Jurisdiction, Result Edit Window (days), Allow Out-of-State Applicants, Allow Overlapping Tests, Daily Test Limit, Scheduling Days, Scheduling Start Time, Scheduling End Time.

**Sign In** — Email, Password, Verification Code, Forgot Password link.

## 4. Workflows

- **Applicant Search/Create** — From the Calendar or Applicant Search, a user searches for the applicant. If there's no match, they either create the applicant on Applicant Profile or use ASWS Import.
- **ASWS Import** — SkillsGate calls the Applicant Search Web Service and creates a read-only applicant with Applicant Source = ASWS.
- **Applicant Edit** — A user edits a manually created applicant on Applicant Profile.
- **Test Scheduling** — An examiner books a test for themselves, a scheduler books one for an examiner in their organization, or an admin books one for any examiner. The business rules are checked before saving. The test appears on the Calendar.
- **Schedule Update/Cancel** — The owning examiner, a scheduler in the same organization, or an admin changes or cancels a test. Cancelling requires a Cancellation Reason.
- **Tablet Testing** — The tablet pulls the day's schedule through the Tablet Schedule and Results Service, the examiner administers the test on the tablet (outside SkillsGate's scope), and the tablet sends results back.
- **Test Result Entry** — An examiner enters or updates results on Test Result Entry, from the Calendar, within the Result Edit Window.
- **Results Export** — The state system pulls completed results through the Test Results Export Service.
- **Audit Flagging** — An auditor sets the Audit Flag on a test schedule.
- **Audit Creation** — An auditor creates an audit from a flagged, completed test, at the examiner or organization level.
- **User Management** — An admin creates, edits, locks, or deactivates users.
- **Organization Management** — An admin creates or edits organizations.
- **Password Reset** — A user requests a reset from Sign In and receives a Password Reset Email.
- **Weekly 2FA** — Once a week, each user must enter a verification code sent by the Weekly Verification Code Email.

## 5. Reports

All reports are run from the Reports screen for a report period (Report Start Date to Report End Date).

| Report | What it shows |
|---|---|
| Test Count Report | How many tests were scheduled and how many were administered during the report period |
| Test Pass Report | How many tests passed and failed during the report period |
| Test Results Data Report | Every data field for each test in the report period, one row per test |

Admins and auditors can run reports for any organization. Schedulers and examiners can run them for their own organization.

## 6. Web services

| Service | Direction | What it does |
|---|---|---|
| Applicant Search Web Service (ASWS) | SkillsGate pulls from the state system | Looks up an applicant in the state's licensing system and returns their details for import |
| Tablet Schedule and Results Service (TSRS) | The tablet pulls from and posts to SkillsGate | Sends the examiner's schedule to the tablet; receives results from the tablet |
| Test Results Export Service (TRES) | The state system pulls from SkillsGate | Returns completed test results for the state to load into its licensing system |

## 7. Business rules

Each rule is a jurisdiction setting that an admin can change on Jurisdiction Settings. The defaults are made up for this project.

| ID | Rule | Default |
|---|---|---|
| BR-01 | Result Edit Window: how many days after the Test Date an examiner can still enter or update results | 3 days |
| BR-02 | Out-of-State Applicants: whether an examiner can test an applicant whose Issuing State is not the examiner's jurisdiction | Allowed |
| BR-03 | Overlapping Tests: whether an examiner can have two tests whose times overlap | Not allowed |
| BR-04 | Daily Test Limit: the most tests an examiner can have on one day | 4 |
| BR-05 | Scheduling Days: the days of the week a test can be scheduled | Monday to Friday |
| BR-06 | Scheduling Hours: the earliest Start Time and latest End Time for a test | 7:00 AM to 6:00 PM |

## 8. Notifications

| Notification | Sent to | When |
|---|---|---|
| Schedule Change Email | The examiner | A scheduler or admin creates, updates, or cancels a test for that examiner. Includes the test details. |
| Flagged Test Results Email | The auditor who flagged the test | Results are entered for an audit-flagged test |
| Flagged Schedule Change Email | The auditor who flagged the test | Anyone updates or cancels an audit-flagged test schedule |
| Password Reset Email | The user | The user requests a password reset |
| Weekly Verification Code Email | Every user | Once a week, for 2FA |
| Test Mismatch Alert | Admins and auditors | The Class, Transmission, Endorsements, or Air Brakes entered in the results don't match what was scheduled |
| Out-of-State Results Alert | Admins of the applicant's issuing jurisdiction | Another state enters test results for one of their applicants |

## 9. Event logging

Every action writes one entry to the Event Log, with Event Type, User ID, Timestamp, Record ID, and Event Details. Only admins can view it.

| Event Type | Written when |
|---|---|
| APPLICANT_CREATED | An applicant is created manually |
| APPLICANT_IMPORTED | An applicant is imported from ASWS |
| APPLICANT_UPDATED | An applicant is edited |
| TEST_SCHEDULED | A test is scheduled |
| TEST_UPDATED | A test schedule is changed |
| TEST_CANCELLED | A test is cancelled |
| RESULTS_ENTERED | Results are entered, on screen or from the tablet |
| RESULTS_UPDATED | Results are changed |
| TEST_FLAGGED | An auditor flags a test for audit |
| AUDIT_CREATED | An audit is created |
| AUDIT_UPDATED | An audit is changed or closed |
| USER_CREATED | A user is created |
| USER_UPDATED | A user's details, role, or status change |
| ORGANIZATION_CREATED | An organization is created |
| ORGANIZATION_UPDATED | An organization is changed |
| SETTING_CHANGED | A jurisdiction setting is changed |
| PASSWORD_RESET_REQUESTED | A user requests a password reset |
| VERIFICATION_CODE_ENTERED | A user completes the weekly 2FA check |
| SCHEDULE_SENT_TO_TABLET | TSRS sends a schedule to a tablet |
| RESULTS_EXPORTED | TRES returns results to a state system |
| REPORT_RUN | A user runs a report |
| NOTIFICATION_SENT | Any notification email is sent |
