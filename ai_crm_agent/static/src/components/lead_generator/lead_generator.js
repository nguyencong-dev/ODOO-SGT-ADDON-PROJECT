/** @odoo-module **/

import { Component, onWillStart, onWillUnmount, useState } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { createExtractionApi } from "../../services/extraction_api";
import { ExtractionProgress } from "../extraction_progress/extraction_progress";
import { ExtractionResult } from "../extraction_result/extraction_result";

const TERMINAL_OR_REVIEW_STATES = new Set(["reviewing", "completed", "failed", "cancelled"]);
const POLL_INTERVAL_MS = 1500;

export class LeadGenerator extends Component {
    static template = "ai_crm_agent.LeadGenerator";
    static components = { ExtractionProgress, ExtractionResult };
    static props = ["*"];

    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
        this.notification = useService("notification");
        this.api = createExtractionApi(this.orm);

        this._pollTimer = null;
        this._unmounted = false;

        this.state = useState({
            loading: true,
            submitting: false,
            cancelling: false,
            busy: false,
            templates: [],
            websiteUrl: "",
            selectedTemplateId: "",
            jobId: null,
            progress: null,
            result: null,
            errorMessage: "",
        });

        onWillStart(async () => {
            await this.initScreen();
        });

        onWillUnmount(() => {
            this._unmounted = true;
            this.stopPolling();
        });
    }

    async initScreen() {
        this.state.loading = true;
        try {
            const templates = await this.api.fetchTemplates();
            this.state.templates = templates;
            if (templates.length && !this.state.selectedTemplateId) {
                this.state.selectedTemplateId = String(templates[0].id);
            }
            const paramJobId = this.props.action?.params?.job_id || this.props.action?.context?.default_job_id;
            if (paramJobId) {
                await this.loadJob(Number(paramJobId));
            }
        } catch (err) {
            this.showError(err);
        } finally {
            this.state.loading = false;
        }
    }

    stopPolling() {
        if (this._pollTimer) {
            clearTimeout(this._pollTimer);
            this._pollTimer = null;
        }
    }

    schedulePoll() {
        this.stopPolling();
        if (this._unmounted || !this.state.jobId) {
            return;
        }
        this._pollTimer = setTimeout(() => {
            this.pollJobOnce();
        }, POLL_INTERVAL_MS);
    }

    async loadJob(jobId) {
        this.state.jobId = jobId;
        this.state.errorMessage = "";
        const prog = await this.api.getProgress(jobId);
        this.state.progress = prog;
        if (TERMINAL_OR_REVIEW_STATES.has(prog.state)) {
            await this.onJobReachedTerminalOrReview(prog);
        } else {
            this.state.result = null;
            this.schedulePoll();
        }
    }

    async pollJobOnce() {
        if (this._unmounted || !this.state.jobId) {
            return;
        }
        try {
            const prog = await this.api.getProgress(this.state.jobId);
            if (this._unmounted) {
                return;
            }
            this.state.progress = prog;
            if (TERMINAL_OR_REVIEW_STATES.has(prog.state)) {
                this.stopPolling();
                await this.onJobReachedTerminalOrReview(prog);
            } else {
                this.schedulePoll();
            }
        } catch (err) {
            this.stopPolling();
            this.showError(err);
        }
    }

    async onJobReachedTerminalOrReview(prog) {
        if (prog.state === "failed") {
            this.state.errorMessage = prog.error_message || "Extraction failed.";
            this.state.result = null;
            return;
        }
        if (prog.state === "cancelled") {
            this.state.result = null;
            this.notification.add("Extraction job cancelled.", { type: "warning" });
            return;
        }
        const res = await this.api.getResult(prog.job_id);
        this.state.result = res;
    }

    async onStartSubmit(ev) {
        ev.preventDefault();
        if (!this.state.websiteUrl.trim()) {
            this.notification.add("Please enter a company website URL.", { type: "warning" });
            return;
        }
        this.stopPolling();
        this.state.submitting = true;
        this.state.errorMessage = "";
        this.state.result = null;
        try {
            const templateId = this.state.selectedTemplateId ? Number(this.state.selectedTemplateId) : false;
            const res = await this.api.startJob(this.state.websiteUrl.trim(), templateId);
            await this.loadJob(res.job_id);
        } catch (err) {
            this.showError(err);
        } finally {
            this.state.submitting = false;
        }
    }

    onCancel = async () => {
        if (!this.state.jobId) {
            return;
        }
        this.state.cancelling = true;
        try {
            await this.api.cancelJob(this.state.jobId);
            await this.pollJobOnce();
        } catch (err) {
            this.showError(err);
        } finally {
            this.state.cancelling = false;
        }
    };

    async onRetry() {
        if (!this.state.jobId) {
            return;
        }
        this.state.errorMessage = "";
        try {
            await this.api.retryJob(this.state.jobId);
            await this.loadJob(this.state.jobId);
        } catch (err) {
            this.showError(err);
        }
    }

    onSaveReview = async (reviewedData) => {
        if (!this.state.jobId) {
            return;
        }
        this.state.busy = true;
        try {
            const updated = await this.api.saveReview(this.state.jobId, reviewedData);
            this.state.result = {
                ...this.state.result,
                reviewed_data: updated.reviewed_data,
                validation_result: updated.validation_result,
                duplicate_result: updated.duplicate_result,
            };
            this.notification.add("Reviewed data saved.", { type: "success" });
        } catch (err) {
            this.showError(err);
        } finally {
            this.state.busy = false;
        }
    };

    onCreateLead = async (forceCreate = false) => {
        if (!this.state.jobId) {
            return;
        }
        this.state.busy = true;
        try {
            const resp = await this.api.createLead(this.state.jobId, forceCreate);
            if (resp.duplicate_warning) {
                this.state.result = {
                    ...this.state.result,
                    duplicate_result: resp.duplicate_result,
                };
                this.notification.add(
                    "Potential duplicate Lead detected. Review duplicates or confirm Create Anyway.",
                    { type: "warning" }
                );
                return;
            }
            const refreshed = await this.api.getResult(this.state.jobId);
            this.state.result = refreshed;
            this.state.progress = await this.api.getProgress(this.state.jobId);
            this.notification.add(
                resp.already_exists ? "CRM Lead was already created for this job." : `CRM Lead created: ${resp.lead_name}`,
                { type: "success" }
            );
        } catch (err) {
            this.showError(err);
        } finally {
            this.state.busy = false;
        }
    };

    onOpenLead = async (leadId) => {
        if (!leadId) {
            return;
        }
        await this.action.doAction({
            type: "ir.actions.act_window",
            res_model: "crm.lead",
            res_id: leadId,
            views: [[false, "form"]],
            target: "current",
        });
    };

    onAnalyzeAgain = () => {
        this.stopPolling();
        if (this.state.result?.website_url && !this.state.websiteUrl) {
            this.state.websiteUrl = this.state.result.website_url;
        }
        this.state.jobId = null;
        this.state.progress = null;
        this.state.result = null;
        this.state.errorMessage = "";
    };

    showError(err) {
        const msg = err?.data?.message || err?.message || "Operation failed.";
        this.state.errorMessage = msg;
        this.notification.add(msg, { type: "danger" });
    }
}

registry.category("actions").add("ai_crm_agent.LeadGenerator", LeadGenerator);
