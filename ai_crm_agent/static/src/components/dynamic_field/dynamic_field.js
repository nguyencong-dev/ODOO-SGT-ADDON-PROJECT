/** @odoo-module **/

import { Component } from "@odoo/owl";
import { safeExternalUrl } from "../../services/extraction_api";

export class DynamicField extends Component {
    static template = "ai_crm_agent.DynamicField";
    static props = {
        field: Object,
        value: { optional: true },
        validationInfo: { type: Object, optional: true },
        sources: { type: Array, optional: true },
        disabled: { type: Boolean, optional: true },
        onChange: Function,
    };

    get displayValue() {
        const val = this.props.value;
        if (val === null || val === undefined) {
            return "";
        }
        if (this.props.field.data_type === "list" && Array.isArray(val)) {
            return val.join(", ");
        }
        return String(val);
    }

    get statusBadge() {
        const status = this.props.validationInfo?.status || "missing";
        const map = {
            valid: { label: "Verified", cls: "text-bg-success" },
            user_edited: { label: "Edited", cls: "text-bg-info" },
            unverified: { label: "Unverified", cls: "text-bg-warning" },
            conflicting: { label: "Conflict", cls: "text-bg-danger" },
            invalid: { label: "Invalid", cls: "text-bg-danger" },
            missing: { label: "Missing", cls: "text-bg-secondary" },
        };
        return map[status] || map.missing;
    }

    get conflictValues() {
        return this.props.validationInfo?.conflict?.values || [];
    }

    get normalizedSources() {
        return (this.props.sources || []).map((s) => ({
            ...s,
            safeUrl: safeExternalUrl(s.source_url),
        }));
    }

    onTextInput(ev) {
        const raw = ev.target.value;
        const dtype = this.props.field.data_type;
        if (dtype === "list") {
            const list = raw
                .split(/[,;\n]+/)
                .map((x) => x.trim())
                .filter(Boolean);
            this.props.onChange(this.props.field.key, list.length ? list : null);
            return;
        }
        if (dtype === "integer") {
            const cleaned = raw.trim();
            if (!cleaned) {
                this.props.onChange(this.props.field.key, null);
                return;
            }
            const parsed = Number.parseInt(cleaned, 10);
            this.props.onChange(this.props.field.key, Number.isNaN(parsed) ? cleaned : parsed);
            return;
        }
        if (dtype === "float") {
            const cleaned = raw.trim();
            if (!cleaned) {
                this.props.onChange(this.props.field.key, null);
                return;
            }
            const parsed = Number.parseFloat(cleaned);
            this.props.onChange(this.props.field.key, Number.isNaN(parsed) ? cleaned : parsed);
            return;
        }
        this.props.onChange(this.props.field.key, raw.trim() ? raw : null);
    }

    onCheckboxChange(ev) {
        this.props.onChange(this.props.field.key, Boolean(ev.target.checked));
    }

    selectConflictCandidate(candidate) {
        this.props.onChange(this.props.field.key, candidate);
    }
}
