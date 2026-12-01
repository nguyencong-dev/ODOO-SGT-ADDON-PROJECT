/** @odoo-module **/

import { Component, useState, onWillUpdateProps } from "@odoo/owl";
import { safeExternalUrl } from "../../services/extraction_api";
import { DynamicField } from "../dynamic_field/dynamic_field";

export class ExtractionResult extends Component {
    static template = "ai_crm_agent.ExtractionResult";
    static components = { DynamicField };
    static props = {
        result: Object,
        busy: { type: Boolean, optional: true },
        onSaveReview: Function,
        onCreateLead: Function,
        onOpenLead: Function,
        onCancel: Function,
        onAnalyzeAgain: Function,
    };

    setup() {
        this.state = useState({
            formData: { ...(this.props.result.reviewed_data || this.props.result.extracted_data || {}) },
            dirty: false,
            showDetailsTab: "fields",
        });

        onWillUpdateProps((nextProps) => {
            if (!this.state.dirty && nextProps.result?.job_id) {
                this.state.formData = {
                    ...(nextProps.result.reviewed_data || nextProps.result.extracted_data || {}),
                };
            }
        });
    }

    get fieldsSpec() {
        return (this.props.result.template_snapshot?.fields || []).filter((f) => f.active !== false);
    }

    get isReadOnly() {
        return this.props.result.state !== "reviewing" || Boolean(this.props.result.lead_id);
    }

    get safeWebsiteUrl() {
        return safeExternalUrl(this.props.result.website_url);
    }

    get duplicateMatches() {
        return this.props.result.duplicate_result?.matches || [];
    }

    sourcesForField(fieldKey) {
        return (this.props.result.sources || []).filter((s) => s.field_key === fieldKey);
    }

    validationForField(fieldKey) {
        return (this.props.result.validation_result?.fields || {})[fieldKey] || {};
    }

    onFieldChange = (fieldKey, newValue) => {
        this.state.formData[fieldKey] = newValue;
        this.state.dirty = true;
    };

    async handleSaveReview() {
        await this.props.onSaveReview({ ...this.state.formData });
        this.state.dirty = false;
    }

    async handleCreateLead(forceCreate = false) {
        if (this.state.dirty) {
            await this.props.onSaveReview({ ...this.state.formData });
            this.state.dirty = false;
        }
        await this.props.onCreateLead(forceCreate);
    }

    switchTab(tab) {
        this.state.showDetailsTab = tab;
    }
}
