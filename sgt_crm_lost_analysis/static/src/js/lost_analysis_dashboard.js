/** @odoo-module **/

import { Component, onWillStart, useState } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";

const emptyFilters = () => ({
    date_from: "",
    date_to: "",
    salesperson_id: "",
    source_id: "",
    lost_reason_id: "",
    competitor_id: "",
    lost_category_id: "",
    event: "",
});

export class LostAnalysisDashboard extends Component {
    static template = "sgt_crm_lost_analysis.LostAnalysisDashboard";

    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
        this.notification = useService("notification");

        this.state = useState({
            loading: true,
            error: "",
            filters: emptyFilters(),
            appliedFilters: emptyFilters(),
            options: {
                salespeople: [],
                sources: [],
                reasons: [],
                competitors: [],
                categories: [],
            },
            data: null,
        });

        this.requestId = 0;

        onWillStart(async () => {
            await this.loadInitialData();
        });
    }

    async loadInitialData() {
        this.state.loading = true;
        try {
            const [options, data] = await Promise.all([
                this.orm.call("sgt.crm.lost.analytics", "get_filter_options", []),
                this.orm.call("sgt.crm.lost.analytics", "get_dashboard_data", [emptyFilters()]),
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
        const currentReq = ++this.requestId;
        this.state.loading = true;

        try {
            const filters = { ...this.state.filters };
            const data = await this.orm.call(
                "sgt.crm.lost.analytics",
                "get_dashboard_data",
                [filters]
            );

            if (currentReq !== this.requestId) {
                return;
            }

            this.state.data = data;
            this.state.appliedFilters = filters;
            this.state.error = "";
        } catch (error) {
            if (currentReq === this.requestId) {
                this.handleError(error);
            }
        } finally {
            if (currentReq === this.requestId) {
                this.state.loading = false;
            }
        }
    }

    handleError(error) {
        const message = error.data?.message || error.message || "Không thể tải dữ liệu Dashboard.";
        this.state.error = message;
        this.notification.add(message, { type: "danger" });
    }

    onFilterChange(event) {
        const { name, value } = event.target;
        if (["salesperson_id", "source_id", "lost_reason_id", "competitor_id", "lost_category_id"].includes(name)) {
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

    formatCurrency(value) {
        return new Intl.NumberFormat("vi-VN", {
            style: "currency",
            currency: "VND",
            maximumFractionDigits: 0,
        }).format(Number(value || 0));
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
                label: "Tổng Deal Bị Lost",
                value: this.formatNumber(k.total_lost_deals),
                desc: `Tỷ lệ: ${this.formatNumber(k.lost_rate, 1)}%`,
                color: "text-danger",
                icon: "fa-times-circle",
            },
            {
                label: "Doanh Thu Tổn Thất",
                value: this.formatCurrency(k.total_lost_revenue),
                desc: `TB: ${this.formatCurrency(k.avg_lost_deal_value)} / deal`,
                color: "text-warning",
                icon: "fa-money",
            },
            {
                label: "Lý Do Lost Hàng Đầu",
                value: k.top_reason || "Chưa có",
                desc: "",
                color: "text-primary",
                icon: "fa-bullseye",
            },
            {
                label: "Đối Thủ Chiếm Ưu Thế",
                value: k.top_competitor || "Chưa có",
                desc: "",
                color: "text-info",
                icon: "fa-shield",
            },
            {
                label: "Nguồn Lead Lost Nhiều Nhất",
                value: k.top_source || "Chưa có",
                desc: "",
                color: "text-secondary",
                icon: "fa-bullhorn",
            },
        ];
    }

    openPivotView() {
        this.action.doAction({
            type: "ir.actions.act_window",
            name: "Phân tích Deal Lost (Pivot)",
            res_model: "crm.lead",
            views: [
                [false, "pivot"],
                [false, "graph"],
                [false, "list"],
            ],
            domain: [["active", "=", false], ["probability", "=", 0]],
            context: {
                search_default_lost: 1,
                pivot_measures: ["expected_revenue", "__count"],
                pivot_row_groupby: ["lost_reason_id", "lost_category_id"],
                pivot_column_groupby: ["date_closed:month"],
            },
        });
    }

    openGraphView() {
        this.action.doAction({
            type: "ir.actions.act_window",
            name: "Biểu đồ Deal Lost",
            res_model: "crm.lead",
            views: [
                [false, "graph"],
                [false, "pivot"],
                [false, "list"],
            ],
            domain: [["active", "=", false], ["probability", "=", 0]],
            context: {
                search_default_lost: 1,
            },
        });
    }

    openListView() {
        this.action.doAction({
            type: "ir.actions.act_window",
            name: "Danh sách Deal Lost",
            res_model: "crm.lead",
            views: [
                [false, "list"],
                [false, "form"],
            ],
            domain: [["active", "=", false], ["probability", "=", 0]],
            context: {
                search_default_lost: 1,
            },
        });
    }

    exportCsv() {
        const data = this.state.data;
        if (!data) return;

        const rows = [["Section", "Tên / Chỉ số", "Số lượng", "Doanh thu (VND)", "Tỷ lệ (%)"]];

        // KPI
        for (const [k, v] of Object.entries(data.kpis)) {
            rows.push(["KPI", k, v, "", ""]);
        }

        // Charts
        for (const [chartKey, items] of Object.entries(data.charts)) {
            for (const item of items) {
                rows.push([
                    chartKey,
                    item.label || item.month_key,
                    item.count,
                    item.revenue,
                    item.percent !== undefined ? `${item.percent}%` : "",
                ]);
            }
        }

        const escapeCell = (val) => {
            let str = String(val ?? "");
            if (/^[=+\-@\t\r]/.test(str)) str = "'" + str;
            return `"${str.replace(/"/g, '""')}"`;
        };

        const csvContent = "\uFEFF" + rows.map((r) => r.map(escapeCell).join(",")).join("\r\n");
        const blob = new Blob([csvContent], { type: "text/csv;charset=utf-8;" });
        const url = URL.createObjectURL(blob);
        const link = document.createElement("a");
        link.href = url;
        link.download = `lost_deal_analysis_${new Date().toISOString().slice(0, 10)}.csv`;
        document.body.appendChild(link);
        link.click();
        link.remove();
        URL.revokeObjectURL(url);
    }
}

registry.category("actions").add("sgt_crm_lost_analysis.Dashboard", LostAnalysisDashboard);
