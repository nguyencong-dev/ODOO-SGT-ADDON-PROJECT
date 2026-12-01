/** @odoo-module **/

export function safeExternalUrl(url) {
    if (!url || typeof url !== "string") {
        return "";
    }
    const trimmed = url.trim();
    if (/^https?:\/\//i.test(trimmed)) {
        return trimmed;
    }
    return "";
}

export function createExtractionApi(orm) {
    return {
        fetchTemplates() {
            return orm.searchRead(
                "ai.extraction.template",
                [["active", "=", true]],
                ["id", "name", "code", "description", "field_count"],
                { order: "name asc" }
            );
        },
        startJob(websiteUrl, templateId) {
            return orm.call("ai.extraction.job", "action_start", [websiteUrl, templateId || false]);
        },
        getProgress(jobId) {
            return orm.call("ai.extraction.job", "get_progress", [[jobId]]);
        },
        getResult(jobId) {
            return orm.call("ai.extraction.job", "get_result", [[jobId]]);
        },
        cancelJob(jobId) {
            return orm.call("ai.extraction.job", "action_cancel", [[jobId]]);
        },
        retryJob(jobId) {
            return orm.call("ai.extraction.job", "action_retry", [[jobId]]);
        },
        saveReview(jobId, reviewedData) {
            return orm.call("ai.extraction.job", "action_save_review", [[jobId], reviewedData]);
        },
        createLead(jobId, forceCreate = false) {
            return orm.call("ai.extraction.job", "action_create_lead", [[jobId]], {
                force_create: Boolean(forceCreate),
            });
        },
        getDashboardMetrics() {
            return orm.call("ai.extraction.job", "get_dashboard_metrics", []);
        },
    };
}
