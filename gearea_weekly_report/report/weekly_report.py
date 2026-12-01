from odoo import api, models


class GeareaWeeklyReport(models.AbstractModel):
    _name = "report.gearea_weekly_report.weekly_report_document"
    _description = "GEAREA Weekly Report PDF"

    @api.model
    def _get_report_values(self, docids, data=None):
        wizards = self.env["gearea.weekly.report.wizard"].browse(docids).exists()
        report_data = {wizard.id: wizard._prepare_report_data() for wizard in wizards}
        return {
            "doc_ids": wizards.ids,
            "doc_model": "gearea.weekly.report.wizard",
            "docs": wizards,
            "report_data": report_data,
        }
