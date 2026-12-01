/** @odoo-module **/

import { Component, onWillStart, useState } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";

export class HRDashboard extends Component {
    static template = "sgt_hr_analytics.Dashboard";

    setup() {
        this.orm = useService("orm");
        this.requestId = 0;
        const filters = this.defaultFilters();

        this.state = useState({
            loading: false,
            error: "",
            filters: { ...filters },
            appliedFilters: { ...filters },
            options: {
                departments: [],
                employees: [],
            },
            data: null,
        });

        onWillStart(async () => {
            await Promise.all([
                this.loadOptions(),
                this.loadDashboard({ ...filters }),
            ]);
        });
    }

    defaultFilters() {
        return {
            period: "month",
            date_from: "",
            date_to: "",
            department_id: false,
            employee_id: false,
        };
    }

    async loadOptions() {
        try {
            const options = await this.orm.call(
                "sgt.hr.analytics", "get_filter_options", []
            );
            this.state.options = options;
        } catch (error) {
            console.error("HR filter options error:", error);
            this.state.error = this.errorMessage(error);
        }
    }

    async loadDashboard(filters) {
        const requestId = ++this.requestId;
        this.state.loading = true;
        this.state.error = "";

        try {
            const result = await this.orm.call(
                "sgt.hr.analytics", "get_dashboard_data", [filters]
            );
            if (requestId !== this.requestId) {
                return;
            }
            this.state.data = result;
            this.state.appliedFilters = { ...filters };
        } catch (error) {
            if (requestId === this.requestId) {
                console.error("HR Dashboard error:", error);
                this.state.error = this.errorMessage(error);
            }
        } finally {
            if (requestId === this.requestId) {
                this.state.loading = false;
            }
        }
    }

    errorMessage(error) {
        return (
            error?.data?.message ||
            error?.message ||
            "Unable to load HR Analytics data."
        );
    }

    onPeriodChange(event) {
        const period = event.target.value;
        this.state.filters.period = period;
        if (period !== "custom") {
            this.state.filters.date_from = "";
            this.state.filters.date_to = "";
        }
    }

    onDateFromChange(event) {
        this.state.filters.period = "custom";
        this.state.filters.date_from = event.target.value;
    }

    onDateToChange(event) {
        this.state.filters.period = "custom";
        this.state.filters.date_to = event.target.value;
    }

    onDepartmentChange(event) {
        const value = event.target.value;
        this.state.filters.department_id = value ? Number(value) : false;
        this.state.filters.employee_id = false;
    }

    onEmployeeChange(event) {
        const value = event.target.value;
        this.state.filters.employee_id = value ? Number(value) : false;
    }

    get filteredEmployees() {
        const departmentId = this.state.filters.department_id;
        const employees = this.state.options.employees || [];
        if (!departmentId) {
            return employees;
        }
        return employees.filter(
            (employee) => employee.department_id === departmentId
        );
    }

    async applyFilters() {
        const filters = { ...this.state.filters };
        if (filters.period === "custom") {
            if (!filters.date_from || !filters.date_to) {
                this.state.error = "Please select both From Date and To Date.";
                return;
            }
            if (filters.date_from > filters.date_to) {
                this.state.error = "From Date must not be after To Date.";
                return;
            }
        }
        await this.loadDashboard(filters);
    }

    async resetFilters() {
        const filters = this.defaultFilters();
        this.state.filters = { ...filters };
        await this.loadDashboard(filters);
    }

    async refreshDashboard() {
        await this.loadDashboard({ ...this.state.appliedFilters });
    }

    formatNumber(value) {
        return new Intl.NumberFormat("vi-VN", {
            maximumFractionDigits: 2,
        }).format(Number(value || 0));
    }

    formatHours(value) {
        return `${this.formatNumber(value)} h`;
    }

    formatPercent(value) {
        return `${this.formatNumber(value)}%`;
    }

    get kpiCards() {
        const k = this.state.data?.kpis || {};
        return [
            {
                key: "employees",
                label: "Total Employees",
                value: this.formatNumber(k.employees),
                icon: "fa-users",
                tone: "blue",
            },
            {
                key: "checked_in",
                label: "Checked In",
                value: this.formatNumber(k.checked_in),
                icon: "fa-sign-in",
                tone: "green",
            },
            {
                key: "checked_out",
                label: "Checked Out",
                value: this.formatNumber(k.checked_out),
                icon: "fa-sign-out",
                tone: "teal",
            },
            {
                key: "late",
                label: "Late",
                value: this.formatNumber(k.late),
                icon: "fa-clock-o",
                tone: "orange",
            },
            {
                key: "early_leave",
                label: "Early Leave",
                value: this.formatNumber(k.early_leave),
                icon: "fa-hourglass-end",
                tone: "amber",
            },
            {
                key: "absent",
                label: "Absent",
                value: this.formatNumber(k.absent),
                icon: "fa-user-times",
                tone: "red",
            },
            {
                key: "missing_checkout",
                label: "Missing Checkout",
                value: this.formatNumber(k.missing_checkout),
                icon: "fa-exclamation-triangle",
                tone: "red",
            },
            {
                key: "worked_hours",
                label: "Worked Hours",
                value: this.formatHours(k.worked_hours),
                icon: "fa-calendar-check-o",
                tone: "purple",
            },
            {
                key: "avg_hours",
                label: "Average Hours",
                value: this.formatHours(k.avg_hours),
                icon: "fa-bar-chart",
                tone: "blue",
            },
            {
                key: "attendance_rate",
                label: "Attendance Rate",
                value: this.formatPercent(k.attendance_rate),
                icon: "fa-percent",
                tone: "green",
            },
        ];
    }

    get trendRows() {
        return this.state.data?.charts?.trend || [];
    }

    get distributionRows() {
        return this.state.data?.charts?.distribution || [];
    }

    get departmentRows() {
        return this.state.data?.charts?.department || [];
    }

    get watchList() {
        return this.state.data?.employee_watch_list || [];
    }

    get recentLogs() {
        return this.state.data?.recent_logs || [];
    }

    get trendMax() {
        return Math.max(
            1,
            ...this.trendRows.map((row) =>
                Math.max(row.present || 0, row.absent || 0, row.late || 0)
            )
        );
    }

    get departmentMax() {
        return Math.max(
            1,
            ...this.departmentRows.map((row) => row.present || 0)
        );
    }

    get distributionTotal() {
        return this.distributionRows.reduce(
            (total, row) => total + (row.count || 0), 0
        );
    }

    barWidth(value, max) {
        if (!value || !max) {
            return "0%";
        }
        const percentage = (value / max) * 100;
        return `${Math.max(2, Math.min(100, percentage))}%`;
    }

    get appliedPeriodLabel() {
        const meta = this.state.data?.meta;
        if (!meta) {
            return "";
        }
        return `${meta.date_from} → ${meta.date_to}`;
    }

    logStatusClass(log) {
        return log.status === "Missing Checkout"
            ? "hr-status--warning"
            : "hr-status--success";
    }
}

registry.category("actions").add("sgt_hr_analytics.Dashboard", HRDashboard);