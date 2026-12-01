import logging
from odoo import api, models
from ..services.google_sheet_service import GoogleSheetService

_logger = logging.getLogger(__name__)

class CrmLead(models.Model):
    _inherit = "crm.lead"

    @api.model_create_multi
    def create(self, vals_list):
        _logger.info(
            "TASK13 CREATE CALLED - from_bulk_deal_wizard=%s",
            self.env.context.get("from_bulk_deal_wizard"),
        )

        leads = super().create(vals_list)

        if not self.env.context.get("from_bulk_deal_wizard"):
            return leads

        for lead in leads:
            try:
                _logger.info(
                    "TASK13 logging Deal %s to Google Sheet",
                    lead.id,
                )

                lead._log_to_google_sheet()

            except Exception:
                _logger.exception(
                    "Failed to log Deal %s to Google Sheet",
                    lead.id,
                )

        return leads

    def _log_to_google_sheet(self):
        self.ensure_one()
        params = self.env["ir.config_parameter"].sudo()
        credentials_path = params.get_param("sgt_google_sheet_log.credentials_path")
        spreadsheet_id = params.get_param("sgt_google_sheet_log.spreadsheet_id")
        sheet_name = params.get_param("sgt_google_sheet_log.sheet_name", "Sheet1")
        if not credentials_path:
            raise ValueError("Google credentials path is not configured")
        if not spreadsheet_id:
            raise ValueError("Google Spreadsheet ID is not configured")
        service = GoogleSheetService(
            credentials_path=credentials_path,
            spreadsheet_id=spreadsheet_id,
            sheet_name=sheet_name,
        )
        row = [
            str(self.create_date or ""),
            self.id,
            self.name or "",
            self.partner_id.name or self.contact_name or "",
            self.partner_id.phone or self.phone or "",
            self.partner_id.email or self.email_from or "",
            self.expected_revenue or 0,
            self.x_event or "",
            self.x_event_location or "",
            self.source_id.name or "",
            self.create_uid.name or "",
        ]
        service.append_row(row)
        _logger.info("Deal %s logged to Google Sheet successfully", self.id)