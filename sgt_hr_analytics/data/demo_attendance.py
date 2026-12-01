from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

Employee = env["hr.employee"]
Department = env["hr.department"]
Attendance = env["hr.attendance"]
Calendar = env["resource.calendar"]

VN_TZ = ZoneInfo("Asia/Ho_Chi_Minh")
DEMO_MONDAY = date(2026, 10, 5)
PREFIX = "Task22 Demo"

def to_utc(day, hour, minute=0):
    local_dt = datetime(
        day.year,
        day.month,
        day.day,
        hour,
        minute,
        tzinfo=VN_TZ,
    )
    return local_dt.astimezone(timezone.utc).replace(tzinfo=None)

def get_or_create(model, domain, values):
    records = model.with_context(active_test=False).search(domain, limit=2)
    if len(records) > 1:
        raise ValueError(f"Duplicate records: {domain}")
    if records:
        return records[0]
    return model.create(values)

print("\n=== WORKING SCHEDULE ===")
calendar_name = f"{PREFIX} 09:00-17:00"
schedule_lines = []

for weekday in range(5):
    for period, hour_from, hour_to in [
        ("morning", 9.0, 13.0),
        ("afternoon", 13.0, 17.0),
    ]:
        schedule_lines.append((0, 0, {
            "name": f"Demo {weekday} {period}",
            "dayofweek": str(weekday),
            "day_period": period,
            "hour_from": hour_from,
            "hour_to": hour_to,
        }))

calendar = get_or_create(
    Calendar,
    [("name", "=", calendar_name)],
    {
        "name": calendar_name,
        "tz": "Asia/Ho_Chi_Minh",
        "attendance_ids": schedule_lines,
    },
)
print("Calendar:", calendar.name)

print("\n=== DEPARTMENTS ===")
department_names = [
    "Task22 Demo IT",
    "Task22 Demo Sales",
    "Task22 Demo HR",
]
departments = []

for name in department_names:
    values = {"name": name}
    if "company_id" in Department._fields:
        values["company_id"] = env.company.id

    department = get_or_create(
        Department,
        [("name", "=", name)],
        values,
    )
    departments.append(department)
    print("[OK]", department.name)

print("\n=== EMPLOYEES ===")
employee_names = [
    "Task22 Demo Nguyen An",
    "Task22 Demo Tran Binh",
    "Task22 Demo Le Chi",
    "Task22 Demo Pham Dung",
    "Task22 Demo Hoang Giang",
    "Task22 Demo Vo Huy",
    "Task22 Demo Dang Khoa",
    "Task22 Demo Bui Linh",
    "Task22 Demo Do Minh",
    "Task22 Demo Phan Nam",
]
employees = []

for index, name in enumerate(employee_names):
    department = departments[index % 3]
    values = {
        "name": name,
        "department_id": department.id,
        "resource_calendar_id": calendar.id,
    }

    if "company_id" in Employee._fields:
        values["company_id"] = env.company.id

    employee = get_or_create(
        Employee,
        [("name", "=", name)],
        values,
    )

    if employee.resource_calendar_id.id != calendar.id:
        employee.write({"resource_calendar_id": calendar.id})

    if employee.resource_calendar_id.id != calendar.id:
        raise ValueError(f"Cannot assign schedule to {name}")

    employees.append(employee)
    print("[OK]", employee.name, "|", department.name)

print("\n=== ATTENDANCE LOGS ===")
created = 0
skipped = 0

for emp_index, employee in enumerate(employees, start=1):
    for day_index in range(5):
        work_day = DEMO_MONDAY + timedelta(days=day_index)

        if emp_index == 5 and day_index == 0:
            print("[ABSENT]", employee.name, work_day)
            continue
        if emp_index == 8 and day_index == 3:
            print("[ABSENT]", employee.name, work_day)
            continue

        checkin_hour = 9
        checkin_minute = 0
        checkout_hour = 17
        checkout_minute = 0

        if (
            (emp_index == 2 and day_index == 1)
            or (emp_index == 6 and day_index in [0, 2])
            or (emp_index == 10 and day_index == 4)
        ):
            checkin_minute = 30
            print("[LATE]", employee.name, work_day)

        if (
            (emp_index == 3 and day_index == 2)
            or (emp_index == 7 and day_index in [3, 4])
        ):
            checkout_hour = 16
            print("[EARLY]", employee.name, work_day)

        missing_checkout = emp_index == 4 and day_index == 4
        check_in = to_utc(work_day, checkin_hour, checkin_minute)
        check_out = (
            False
            if missing_checkout
            else to_utc(work_day, checkout_hour, checkout_minute)
        )
        next_day = work_day + timedelta(days=1)

        existing = Attendance.search([
            ("employee_id", "=", employee.id),
            ("check_in", ">=", to_utc(work_day, 0)),
            ("check_in", "<", to_utc(next_day, 0)),
        ], limit=1)

        if existing:
            skipped += 1
            continue

        Attendance.create({
            "employee_id": employee.id,
            "check_in": check_in,
            "check_out": check_out,
        })
        created += 1

        if missing_checkout:
            print("[MISSING CHECKOUT]", employee.name, work_day)

start_utc = to_utc(DEMO_MONDAY, 0)
end_utc = to_utc(DEMO_MONDAY + timedelta(days=5), 0)
demo_logs = Attendance.search([
    ("employee_id", "in", [employee.id for employee in employees]),
    ("check_in", ">=", start_utc),
    ("check_in", "<", end_utc),
])
open_logs = demo_logs.filtered(lambda record: not record.check_out)

print("\n=== DEMO SUMMARY ===")
print("Departments:", len(departments))
print("Employees:", len(employees))
print("Attendance records:", len(demo_logs))
print("New records:", created)
print("Skipped existing:", skipped)
print("Missing checkout:", len(open_logs))

if len(demo_logs) != 48 or len(open_logs) != 1:
    raise AssertionError(
        "Unexpected demo data counts; transaction will not be committed."
    )

env.cr.commit()

print("\n=== DEMO DATA READY ===")
print("Period: 2026-10-05 to 2026-10-09")
print("DATABASE COMMITTED")