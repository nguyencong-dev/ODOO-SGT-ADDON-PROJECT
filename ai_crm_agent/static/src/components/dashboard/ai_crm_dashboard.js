/** @odoo-module **/

import { Component, onWillStart, useState } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { createExtractionApi } from "../../services/extraction_api";

export class AiCrmDashboard extends Component {
    static template = "ai_crm_agent.Dashboard";
    static props = ["*"];

    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
        this.notification = useService("notification");
        this.api = createExtractionApi(this.orm);
        this.state = useState({
            loading: true,
            metrics: null,
        });

        onWillStart(async () => {
            await this.refresh();
        });
    }

    async refresh() {
        this.state.loading = true;
        try {
            this.state.metrics = await this.api.getDashboardMetrics();
        } catch (err) {
            this.notification.add(err?.data?.message || err?.message || "Failed to load dashboard.", {
                type: "danger",
            });
        } finally {
            this.state.loading = false;
        }
    }

    openJobInGenerator(jobId) {
        this.action.doAction({
            type: "ir.actions.client",
            tag: "ai_crm_agent.LeadGenerator",
            params: { job_id: jobId },
        });
    }

    openLead(leadId) {
        this.action.doAction({
            type: "ir.actions.act_window",
            res_model: "crm.lead",
            res_id: leadId,
            views: [[false, "form"]],
            target: "current",
        });
    }
}

registry.category("actions").add("ai_crm_agent.Dashboard", AiCrmDashboard);
