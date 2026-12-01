import json
from odoo import api, fields, models
from odoo.exceptions import UserError

class CRMAnalyticsExport(models.TransientModel):
    _name = "sgt.crm.analytics.export"
    _description = "CRM Analytics Export"

    filters_json = fields.Text(
        string="Dashboard Filters",
        default="{}",
        required=True,
    )

    def get_report_payload(self):
        self.ensure_one()
        filters = json.loads(self.filters_json or "{}")
        return self.env["sgt.crm.analytics"].get_dashboard_data(filters)

    def get_filter_summary(self):
        self.ensure_one()
        filters = json.loads(self.filters_json or "{}")
        definitions = [
            ("date_from", "Date From", None),
            ("date_to", "Date To", None),
            ("salesperson_id", "Salesperson", "res.users"),
            ("event", "Event", None),
            ("country_id", "Country", "res.country"),
            ("source_id", "Source", "utm.source"),
        ]
        result = []

        for key, label, model_name in definitions:
            value = filters.get(key)
            if not value:
                continue

            display_value = str(value)
            if model_name:
                record = self.env[model_name].browse(int(value)).exists()
                display_value = record.display_name if record else f"ID {value}"

            result.append({
                "label": label,
                "value": display_value,
            })

        return result

class CRMAnalyticsExportAction(models.AbstractModel):
    _inherit = "sgt.crm.analytics"

    @api.model
    def action_export_pdf(self, filters=None):
        filters = filters or {}
        if not isinstance(filters, dict):
            raise UserError("Invalid dashboard filters.")

        self._build_domain(filters)
        export = self.env["sgt.crm.analytics.export"].create({
            "filters_json": json.dumps(filters),
        })
        report = self.env.ref(
            "sgt_crm_analytics.action_report_crm_dashboard"
        )
        return report.report_action(export)