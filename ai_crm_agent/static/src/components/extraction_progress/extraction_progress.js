/** @odoo-module **/

import { Component } from "@odoo/owl";

export class ExtractionProgress extends Component {
    static template = "ai_crm_agent.ExtractionProgress";
    static props = {
        progress: Object,
        cancelling: { type: Boolean, optional: true },
        onCancel: Function,
    };

    get stateLabel() {
        const labels = {
            pending: "Queued",
            crawling: "Crawling Website",
            extracting: "Extracting Structured Data",
            researching: "Research Agent Investigating Missing Info",
            validating: "Validating Data & Evidence",
            reviewing: "Ready for Human Review",
            completed: "Completed",
            failed: "Failed",
            cancelled: "Cancelled",
        };
        return labels[this.props.progress.state] || this.props.progress.state;
    }

    get missingList() {
        return this.props.progress.missing_fields || [];
    }
}
