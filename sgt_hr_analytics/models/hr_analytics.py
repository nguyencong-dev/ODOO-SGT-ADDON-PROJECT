from collections import defaultdict
from datetime import datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo
from odoo import api, fields, models
from odoo.exceptions import UserError, AccessError

class HRAnalytics(models.AbstractModel):
    _name = "sgt.hr.analytics"
    _description = "HR Attendance Analytics Service"

    @api.model
    def get_filter_options(self):
        self._check_dashboard_access()
        departments = self.env["hr.department"].search([], order="name")
        employees = self.env["hr.employee"].search([], order="name")
        return {
            "departments": [
                {"id": department.id, "name": department.name}
                for department in departments
            ],
            "employees": [
                {
                    "id": employee.id,
                    "name": employee.name,
                    "department_id": employee.department_id.id or False,
                }
                for employee in employees
            ],
        }

    def _get_dates(self, filters):
        today = datetime.now(ZoneInfo("Asia/Ho_Chi_Minh")).date()
        period = filters.get("period", "week")

        if filters.get("date_from") or filters.get("date_to"):
            start = fields.Date.to_date(filters.get("date_from") or today)
            end = fields.Date.to_date(filters.get("date_to") or today)
        elif period == "today":
            start = end = today
        elif period == "month":
            start = today.replace(day=1)
            end = today
        else:
            start = today - timedelta(days=today.weekday())
            end = today

        if not start or not end or start > end:
            raise UserError("Invalid attendance date range.")
        if (end - start).days > 92:
            raise UserError("Please select a period of at most 93 days.")

        return start, end

    def _calendar_times(self, employee, work_day):
        calendar = employee.resource_calendar_id
        if not calendar:
            return None

        lines = calendar.attendance_ids.filtered(
            lambda line: (
                line.dayofweek == str(work_day.weekday())
                and line.hour_to > line.hour_from
            )
        )
        if not lines:
            return None

        tz = ZoneInfo(calendar.tz or "Asia/Ho_Chi_Minh")
        midnight = datetime.combine(work_day, time.min, tzinfo=tz)
        start = midnight + timedelta(
            hours=min(line.hour_from for line in lines)
        )
        end = midnight + timedelta(
            hours=max(line.hour_to for line in lines)
        )
        return start, end

    def _employee_timezone(self, employee):
        calendar = employee.resource_calendar_id
        return ZoneInfo(
            calendar.tz if calendar and calendar.tz else "Asia/Ho_Chi_Minh"
        )

    def _local_datetime(self, value, tz):
        dt = fields.Datetime.to_datetime(value)
        if not dt:
            return None
        return dt.replace(tzinfo=timezone.utc).astimezone(tz)

    @api.model
    def get_dashboard_data(self, filters=None):
        self._check_dashboard_access()
        filters = filters or {}
        if not isinstance(filters, dict):
            raise UserError("Invalid dashboard filters.")

        date_from, date_to = self._get_dates(filters)
        employee_domain = []
        department_id = filters.get("department_id")
        employee_id = filters.get("employee_id")

        if department_id:
            employee_domain.append(("department_id", "=", int(department_id)))
        if employee_id:
            employee_domain.append(("id", "=", int(employee_id)))

        employees = self.env["hr.employee"].search(
            employee_domain,
            order="name",
        )
        now_utc = datetime.now(timezone.utc)
        search_start = datetime.combine(
            date_from - timedelta(days=1),
            time.min,
        )
        search_end = datetime.combine(
            date_to + timedelta(days=2),
            time.min,
        )

        logs = self.env["hr.attendance"].search([
            ("employee_id", "in", employees.ids),
            ("check_in", ">=", search_start),
            ("check_in", "<", search_end),
        ], order="check_in desc")

        logs_by_day = defaultdict(list)
        period_logs = []

        for log in logs:
            tz = self._employee_timezone(log.employee_id)
            check_in_local = self._local_datetime(log.check_in, tz)
            work_day = check_in_local.date()

            if date_from <= work_day <= date_to:
                logs_by_day[(log.employee_id.id, work_day)].append(log)
                period_logs.append(log)

        checked_in_ids = set()
        checked_out_ids = set()
        late = 0
        early_leave = 0
        absent = 0
        missing_checkout = 0
        worked_hours = 0.0
        expected_days = 0
        present_days = 0
        trend = {}
        distribution = {
            "On Time": 0,
            "Late": 0,
            "Early Leave": 0,
            "Missing Checkout": 0,
            "Absent": 0,
        }
        department_data = {}
        employee_stats = {}

        for offset in range((date_to - date_from).days + 1):
            work_day = date_from + timedelta(days=offset)
            trend[work_day.isoformat()] = {
                "label": work_day.isoformat(),
                "present": 0,
                "absent": 0,
                "late": 0,
                "early_leave": 0,
                "missing_checkout": 0,
            }

        for employee in employees:
            department_name = employee.department_id.name or "No Department"

            if department_name not in department_data:
                department_data[department_name] = {
                    "label": department_name,
                    "employees": 0,
                    "present": 0,
                    "absent": 0,
                    "late": 0,
                    "worked_hours": 0.0,
                }

            dept = department_data[department_name]
            dept["employees"] += 1
            stats = {
                "employee_id": employee.id,
                "employee": employee.name,
                "department": department_name,
                "late": 0,
                "early_leave": 0,
                "absent": 0,
                "missing_checkout": 0,
            }
            employee_stats[employee.id] = stats
            tz = self._employee_timezone(employee)

            for offset in range((date_to - date_from).days + 1):
                work_day = date_from + timedelta(days=offset)
                day_key = work_day.isoformat()
                day_logs = logs_by_day.get((employee.id, work_day), [])
                schedule = self._calendar_times(employee, work_day)

                day_worked = sum(
                    float(log.worked_hours or 0.0)
                    for log in day_logs
                    if log.check_out
                )
                worked_hours += day_worked
                dept["worked_hours"] += day_worked

                if day_logs:
                    checked_in_ids.add(employee.id)
                if any(log.check_out for log in day_logs):
                    checked_out_ids.add(employee.id)

                open_count = sum(1 for log in day_logs if not log.check_out)
                if open_count:
                    missing_checkout += open_count
                    stats["missing_checkout"] += open_count
                    trend[day_key]["missing_checkout"] += open_count

                if not schedule:
                    continue

                shift_start, shift_end = schedule
                started = now_utc >= shift_start.astimezone(timezone.utc)
                ended = now_utc >= shift_end.astimezone(timezone.utc)

                if started or day_logs:
                    expected_days += 1
                    if day_logs:
                        present_days += 1
                        dept["present"] += 1
                        trend[day_key]["present"] += 1

                if not day_logs:
                    if ended:
                        absent += 1
                        stats["absent"] += 1
                        dept["absent"] += 1
                        trend[day_key]["absent"] += 1
                        distribution["Absent"] += 1
                    continue

                first_checkin = min(
                    self._local_datetime(log.check_in, tz)
                    for log in day_logs
                )
                checkouts = [
                    self._local_datetime(log.check_out, tz)
                    for log in day_logs
                    if log.check_out
                ]
                last_checkout = max(checkouts) if checkouts else None
                is_late = first_checkin > shift_start + timedelta(minutes=15)
                is_early = (
                    last_checkout is not None
                    and last_checkout < shift_end - timedelta(minutes=15)
                )

                if is_late:
                    late += 1
                    stats["late"] += 1
                    dept["late"] += 1
                    trend[day_key]["late"] += 1

                if is_early:
                    early_leave += 1
                    stats["early_leave"] += 1
                    trend[day_key]["early_leave"] += 1

                if open_count:
                    distribution["Missing Checkout"] += 1
                elif is_late:
                    distribution["Late"] += 1
                elif is_early:
                    distribution["Early Leave"] += 1
                else:
                    distribution["On Time"] += 1

        employees_count = len(employees)
        attendance_rate = (
            present_days / expected_days * 100 if expected_days else 0
        )
        watch_list = [
            item
            for item in employee_stats.values()
            if (
                item["late"]
                or item["early_leave"]
                or item["absent"]
                or item["missing_checkout"]
            )
        ]
        watch_list.sort(
            key=lambda item: (
                item["absent"],
                item["missing_checkout"],
                item["late"],
                item["early_leave"],
            ),
            reverse=True,
        )

        recent_logs = []
        for log in period_logs[:20]:
            tz = self._employee_timezone(log.employee_id)
            check_in = self._local_datetime(log.check_in, tz)
            check_out = (
                self._local_datetime(log.check_out, tz)
                if log.check_out else None
            )
            recent_logs.append({
                "id": log.id,
                "employee": log.employee_id.name,
                "department": log.employee_id.department_id.name or "No Department",
                "check_in": check_in.strftime("%Y-%m-%d %H:%M"),
                "check_out": (
                    check_out.strftime("%Y-%m-%d %H:%M") if check_out else "-"
                ),
                "worked_hours": round(log.worked_hours or 0, 2),
                "status": (
                    "Checked Out" if log.check_out else "Missing Checkout"
                ),
            })

        return {
            "kpis": {
                "employees": employees_count,
                "checked_in": len(checked_in_ids),
                "checked_out": len(checked_out_ids),
                "late": late,
                "early_leave": early_leave,
                "absent": absent,
                "missing_checkout": missing_checkout,
                "worked_hours": round(worked_hours, 2),
                "avg_hours": round(
                    worked_hours / employees_count,
                    2,
                ) if employees_count else 0,
                "attendance_rate": round(attendance_rate, 2),
            },
            "charts": {
                "trend": list(trend.values()),
                "distribution": [
                    {"label": name, "count": count}
                    for name, count in distribution.items()
                ],
                "department": list(department_data.values()),
            },
            "employee_watch_list": watch_list[:20],
            "recent_logs": recent_logs,
            "meta": {
                "date_from": date_from.isoformat(),
                "date_to": date_to.isoformat(),
                "expected_days": expected_days,
                "present_days": present_days,
                "grace_minutes": 15,
                "attendance_records": len(period_logs),
            },
        }

    def _check_dashboard_access(self):
        if not self.env.user.has_group("hr_attendance.group_hr_attendance_user"):
            raise AccessError("You do not have permission to access HR Analytics.")