/** @odoo-module **/

import { Component, onWillStart, useState } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";

const emptyFilters = () => ({
    date_from: "",
    date_to: "",
    salesperson_id: "",
    event: "",
    country_id: "",
    source_id: "",
});

export class CRMDashboard extends Component {
    static template = "sgt_crm_analytics.CrmDashboard";

    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
        this.notification = useService("notification");
        this.state = useState({
            loading: true,
            error: "",
            filters: emptyFilters(),
            options: {
                salespeople: [],
                events: [],
                countries: [],
                sources: [],
            },
            data: null,
            appliedFilters: emptyFilters(),
        });
        this.chartDefs = [
            { key: "by_day", title: "Leads & Deals by Day" },
            { key: "by_stage", title: "Deals by Stage" },
            { key: "by_salesperson", title: "By Salesperson" },
            { key: "by_event", title: "By Event" },
            { key: "by_source", title: "By Source" },
        ];
        this.requestId = 0;

        onWillStart(async () => {
            await this.loadInitialData();
        });
    }

    async loadInitialData() {
        this.state.loading = true;
        try {
            const [options, data] = await Promise.all([
                this.orm.call(
                    "sgt.crm.analytics",
                    "get_filter_options",
                    []
                ),
                this.orm.call(
                    "sgt.crm.analytics",
                    "get_dashboard_data",
                    [emptyFilters()]
                ),
            ]);
            this.state.options = options;
            this.state.data = data;
            this.state.appliedFilters = emptyFilters();
            this.state.error = "";
        } catch (error) {
            this.handleError(error);
        } finally {
            this.state.loading = false;
        }
    }

    async loadDashboard() {
        const currentRequest = ++this.requestId;
        this.state.loading = true;

        try {
            const filters = { ...this.state.filters };
            const data = await this.orm.call(
                "sgt.crm.analytics",
                "get_dashboard_data",
                [filters]
            );

            if (currentRequest !== this.requestId) {
                return;
            }

            this.state.data = data;
            this.state.appliedFilters = filters;
            this.state.error = "";
        } catch (error) {
            if (currentRequest === this.requestId) {
                this.handleError(error);
            }
        } finally {
            if (currentRequest === this.requestId) {
                this.state.loading = false;
            }
        }
    }

    handleError(error) {
        const message =
            error.data?.message ||
            error.message ||
            "Cannot load CRM Analytics.";

        this.state.error = message;
        this.notification.add(message, { type: "danger" });
    }

    onFilterChange(event) {
        const { name, value } = event.target;

        if (["salesperson_id", "country_id", "source_id"].includes(name)) {
            this.state.filters[name] = value ? Number(value) : "";
        } else {
            this.state.filters[name] = value;
        }
    }

    async applyFilters() {
        await this.loadDashboard();
    }

    async resetFilters() {
        this.state.filters = emptyFilters();
        await this.loadDashboard();
    }

    formatNumber(value, digits = 0) {
        return new Intl.NumberFormat("vi-VN", {
            minimumFractionDigits: digits,
            maximumFractionDigits: digits,
        }).format(Number(value || 0));
    }

    get kpiCards() {
        const k = this.state.data?.kpis || {};
        return [
            {
                label: "Total Leads",
                value: this.formatNumber(k.total_leads),
            },
            {
                label: "Total Deals",
                value: this.formatNumber(k.total_deals),
            },
            {
                label: "Won",
                value: this.formatNumber(k.won),
            },
            {
                label: "Lost",
                value: this.formatNumber(k.lost),
            },
            {
                label: "Conversion Rate",
                value: `${this.formatNumber(k.conversion_rate, 2)}%`,
            },
            {
                label: "Revenue",
                value: this.formatNumber(k.revenue, 2),
            },
            {
                label: "Avg Deal Value",
                value: this.formatNumber(k.avg_deal_value, 2),
            },
            {
                label: "Facebook Leads",
                value: this.formatNumber(k.facebook_leads),
            },
            {
                label: "HubSpot Leads",
                value: this.formatNumber(k.hubspot_leads),
            },
            {
                label: "Website Leads",
                value: this.formatNumber(k.website_leads),
            },
        ];
    }

    getRows(chartKey) {
        const rows = this.state.data?.charts?.[chartKey] || [];
        return chartKey === "by_day" ? rows.slice(-30) : rows.slice(0, 20);
    }

    getRowValue(row, chartKey) {
        return chartKey === "by_stage" ? row.count : row.total;
    }

    barWidth(row, chartKey) {
        const rows = this.getRows(chartKey);
        const max = Math.max(
            1,
            ...rows.map((item) => this.getRowValue(item, chartKey))
        );
        return (this.getRowValue(row, chartKey) / max) * 100;
    }

    segmentWidth(row, field) {
        if (!row.total) {
            return 0;
        }
        return (Number(row[field] || 0) / row.total) * 100;
    }

    exportCsv() {
        const data = this.state.data;
        if (!data) {
            return;
        }

        const rows = [[
            "Section",
            "Metric / Label",
            "Leads",
            "Deals",
            "Total / Count",
            "Value",
        ]];

        const filters = this.state.appliedFilters;
        for (const [key, value] of Object.entries(filters)) {
            rows.push(["Filter", key, "", "", "", value || "All"]);
        }

        for (const [key, value] of Object.entries(data.kpis)) {
            rows.push(["KPI", key, "", "", "", value]);
        }

        for (const [chartKey, chartRows] of Object.entries(data.charts)) {
            for (const row of chartRows) {
                rows.push([
                    chartKey,
                    row.label,
                    row.leads ?? "",
                    row.deals ?? "",
                    row.total ?? row.count ?? 0,
                    "",
                ]);
            }
        }

        const escapeCell = (value) => {
            let text = String(value ?? "");
            if (/^[=+\-@\t\r]/.test(text)) {
                text = "'" + text;
            }
            return `"${text.replace(/"/g, '""')}"`;
        };

        const csv = "\uFEFFsep=,\r\n" + rows
            .map((row) => row.map(escapeCell).join(","))
            .join("\r\n");
        const blob = new Blob(
            [csv],
            { type: "text/csv;charset=utf-8;" }
        );
        const url = URL.createObjectURL(blob);
        const link = document.createElement("a");

        link.href = url;
        link.download = "crm_analytics_dashboard.csv";

        document.body.appendChild(link);
        link.click();
        link.remove();
        URL.revokeObjectURL(url);
    }
    async exportPdf() {
        if (!this.state.data) {
            return;
        }

        try {
            const filters = { ...this.state.appliedFilters };
            const reportAction = await this.orm.call(
                "sgt.crm.analytics",
                "action_export_pdf",
                [filters]
            );
            await this.action.doAction(reportAction);
        } catch (error) {
            this.handleError(error);
        }
    }
}

registry.category("actions").add(
    "sgt_crm_analytics.Dashboard",
    CRMDashboard
);