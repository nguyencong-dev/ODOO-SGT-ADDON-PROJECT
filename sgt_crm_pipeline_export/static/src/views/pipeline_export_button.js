/** @odoo-module **/

import { onWillStart, useState } from "@odoo/owl";
import { _t } from "@web/core/l10n/translation";
import { user } from "@web/core/user";
import { useService } from "@web/core/utils/hooks";
import { patch } from "@web/core/utils/patch";
import { KanbanController } from "@web/views/kanban/kanban_controller";
import { ListController } from "@web/views/list/list_controller";

function buildSearchSummary(searchModel) {
    if (!searchModel || !Array.isArray(searchModel.facets)) {
        return "";
    }
    try {
        const parts = [];
        for (const facet of searchModel.facets) {
            if (facet.type === "groupBy") {
                continue;
            }
            const vals = Array.isArray(facet.values) ? facet.values.join(", ") : "";
            if (facet.title && vals) {
                parts.push(`${facet.title}: ${vals}`);
            } else if (vals || facet.title) {
                parts.push(vals || facet.title);
            }
        }
        return parts.join(" | ");
    } catch {
        return "";
    }
}

function createPipelineExportPatch() {
    return {
        setup() {
            super.setup();
            this._pipelineExportAction = useService("action");
            this._pipelineExportAccess = useState({ allowed: false });

            if (this.props.resModel === "crm.lead" && !this.env.inDialog) {
                onWillStart(async () => {
                    try {
                        this._pipelineExportAccess.allowed = await user.hasGroup(
                            "sales_team.group_sale_manager"
                        );
                    } catch {
                        this._pipelineExportAccess.allowed = false;
                    }
                });
            }
        },

        get canExportCrmPipeline() {
            return Boolean(
                this.props.resModel === "crm.lead" &&
                    !this.env.inDialog &&
                    this._pipelineExportAccess?.allowed
            );
        },

        async onClickExportPipelineXlsx() {
            const activeDomain = this.model?.root?.domain || this.props.domain || [];
            const selectedIds =
                !this.model?.root?.isDomainSelected && Array.isArray(this.model?.root?.selection)
                    ? this.model.root.selection.map((r) => r.resId).filter(Boolean)
                    : [];
            const activeTestFalse =
                this.model?.root?.context?.active_test === false ||
                this.props.context?.active_test === false;
            const searchSummary =
                buildSearchSummary(this.env.searchModel) || _t("All visible pipeline records");

            await this._pipelineExportAction.doAction(
                "sgt_crm_pipeline_export.action_crm_pipeline_export_wizard",
                {
                    additionalContext: {
                        default_active_domain_json: JSON.stringify(activeDomain),
                        default_selected_ids_json: JSON.stringify(selectedIds),
                        default_active_test_false: activeTestFalse,
                        default_search_summary: searchSummary,
                        default_filter_scope: selectedIds.length ? "selected" : "current",
                        default_pipeline_status: "from_view",
                    },
                }
            );
        },
    };
}

patch(ListController.prototype, createPipelineExportPatch());
patch(KanbanController.prototype, createPipelineExportPatch());
