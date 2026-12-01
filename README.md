# Shift Allowance Management System (SAMS)

A runnable FastAPI + SQLite application for shift roster/attendance validation, allowance calculations, comp-off tracking, manager review and payroll export.

## 1. Run on Windows

```powershell
py -3.11 -m venv .venv
.venv\Scripts\activate
python -m pip install --upgrade pip
pip install -r requirements.txt
uvicorn app.main:app --reload
```

Open http://127.0.0.1:8000

## 2. Demo logins

| Role | Username | Password |
|---|---|---|
| HR/Admin | admin | Admin@123 |
| Manager | manager | Manager@123 |
| Employee | emp001 | Employee@123 |

Change demo passwords and SECRET_KEY before any real deployment. This demo uses a local SQLite database.

## 3. Included workflow

1. HR uploads roster, attendance, leave and holiday Excel/CSV files.
2. HR runs monthly validation/calculation.
3. The engine creates day-level results and exceptions.
4. Manager reviews exceptions and approves/rejects comp-off requests and allowance runs.
5. HR marks the run payroll-approved and exports payroll Excel.

## 4. Import templates

Download the sample templates from the HR dashboard or use the files in `sample_data/`.

- Roster: `EmployeeID, EmployeeName, Date, ShiftType`
- Attendance: `EmployeeID, Date, Login, Logout, Status` (Status optional; Present/Absent)
- Leave: `EmployeeID, LeaveType, Date` (one row per leave date)
- Holidays: `Date, HolidayName`
- Employee master: `EmployeeID, EmployeeName, Username, Role, ManagerUsername, Active`

Dates should be Excel dates or `YYYY-MM-DD`. Shift types: Night, Morning, Noon, Off. Leave types: CL, SL, EL, LOP.

## 5. Calculation policy implemented (review before production)

- Working day = rostered non-Off shift AND attendance marked Present (or both punches exist when Status is blank).
- Shift allowance is paid only for a present rostered shift: Night ₹600, Morning ₹400, Noon ₹350.
- Holiday worked = holiday date AND present attendance. The scheduled shift allowance is also calculated for that shift.
- One comp-off credit is generated for each qualifying holiday worked OR weekly-off worked day. A day qualifying under both conditions creates only one credit.
- A weekly off is identified by a roster row with ShiftType `Off`; Sundays are not automatically treated as weekly offs unless rostered as Off.
- Leave is counted from uploaded leave rows. Leave on a day with attendance/roster creates a Leave Conflict exception. Leave does not itself create a working day.
- Missing login/logout, roster without attendance, attendance without roster, leave conflict and unknown employee are flagged.
- Allowance amount is shift-rate sum. Comp-off is a separate balance and is not monetized in payroll export.
- Manager approval is required before HR payroll approval/export.

These are explicit starter assumptions because the brief does not define all edge-case policy precedence. Confirm them with HR/payroll before production use.

## 6. Security / production notes

This is a functional MVP, not a production-certified payroll system. Before real employee data:
- Replace demo credentials and secret key.
- Enforce HTTPS and corporate SSO / Azure AD.
- Add database backups, retention controls, audit review and access provisioning.
- Confirm local labour/policy rules, overnight shift date attribution, grace periods, rounding and approval segregation.
- Deploy behind a production ASGI server and managed database.
