import logging
import xmlrpc.client
from odoo import api, fields, models, _

_logger = logging.getLogger(__name__)

class CrmLead(models.Model):
    _inherit = "crm.lead"

    sync_status = fields.Selection(
        [("pending", "Pending"), ("synced", "Synced"), ("failed", "Failed")],
        string="Odoo2 Sync Status", default="pending", readonly=True, copy=False,
    )
    sync_error = fields.Text(string="Sync Error", readonly=True, copy=False)
    remote_deal_id = fields.Integer(string="Odoo2 Deal ID", readonly=True, copy=False)
    retry_count = fields.Integer(string="Retry Count", default=0, readonly=True, copy=False)

    @api.model_create_multi
    def create(self, vals_list):
        deals = super().create(vals_list)
        for deal in deals:
            if deal.type == "opportunity":
                try:
                    deal._sync_deal_to_odoo2()
                except Exception as e:
                    _logger.exception("Failed to sync Deal %s to Odoo2", deal.id)
                    deal.write({
                        "sync_status": "failed",
                        "sync_error": str(e),
                    })
        return deals

    def _get_remote_connection(self):
        self.ensure_one()
        remote = self.env["sgt.remote.odoo"].search([("active", "=", True)], limit=1)
        if not remote:
            raise Exception("Không tìm thấy cấu hình Odoo2 đang Active.")
        url = remote.url.rstrip("/")
        common = xmlrpc.client.ServerProxy(f"{url}/xmlrpc/2/common")
        uid = common.authenticate(remote.database, remote.username, remote.password, {})
        if not uid:
            raise Exception("Đăng nhập Odoo2 thất bại.")
        models_api = xmlrpc.client.ServerProxy(f"{url}/xmlrpc/2/object")
        return remote, uid, models_api

    def _find_remote_contact(self, remote, uid, models_api):
        self.ensure_one()
        if not self.partner_id:
            return False
        partner = self.partner_id
        domain = []
        if partner.phone and partner.email:
            domain = ["|", ["phone", "=", partner.phone], ["email", "=", partner.email]]
        elif partner.phone:
            domain = [["phone", "=", partner.phone]]
        elif partner.email:
            domain = [["email", "=", partner.email]]
        else:
            return False
        partner_ids = models_api.execute_kw(
            remote.database, uid, remote.password, "res.partner", "search",
            [domain], {"limit": 1},
        )
        return partner_ids[0] if partner_ids else False

    def _find_or_create_remote_source(self, remote, uid, models_api):
        self.ensure_one()
        if not self.source_id:
            return False
        source_name = self.source_id.name
        source_ids = models_api.execute_kw(
            remote.database, uid, remote.password, "utm.source", "search",
            [[["name", "=", source_name]]], {"limit": 1},
        )
        if source_ids:
            return source_ids[0]
        return models_api.execute_kw(
            remote.database, uid, remote.password, "utm.source", "create",
            [{"name": source_name}],
        )

    def _sync_deal_to_odoo2(self):
        self.ensure_one()
        remote, uid, models_api = self._get_remote_connection()
        source_deal_id = f"NL{self.id}"
        remote_deal_ids = models_api.execute_kw(
            remote.database, uid, remote.password, "crm.lead", "search",
            [[["x_deal_id", "=", source_deal_id]]], {"limit": 1},
        )
        remote_partner_id = self._find_remote_contact(remote, uid, models_api)
        remote_source_id = self._find_or_create_remote_source(remote, uid, models_api)
        values = {
            "name": self.name,
            "type": "opportunity",
            "expected_revenue": self.expected_revenue or 0.0,
            "description": str(self.description) if self.description else False,
            "partner_id": remote_partner_id or False,
            "source_id": remote_source_id or False,
            "x_event": self.x_event or False,
            "x_event_location": self.x_event_location or False,
            "x_deal_id": source_deal_id,
        }
        if remote_deal_ids:
            remote_deal_id = remote_deal_ids[0]
            models_api.execute_kw(
                remote.database, uid, remote.password, "crm.lead", "write",
                [[remote_deal_id], values],
            )
        else:
            remote_deal_id = models_api.execute_kw(
                remote.database, uid, remote.password, "crm.lead", "create", [values],
            )
        self.write({
            "sync_status": "synced",
            "sync_error": False,
            "remote_deal_id": remote_deal_id,
        })
        _logger.info(
            "Deal Odoo1 %s synced to Odoo2 Deal %s", self.id, remote_deal_id,
        )
        return remote_deal_id

    def action_retry_sync_odoo2(self):
        for deal in self:
            deal.write({
                "sync_status": "pending",
                "sync_error": False,
                "retry_count": deal.retry_count + 1,
            })
            try:
                deal._sync_deal_to_odoo2()
            except Exception as e:
                _logger.exception("Retry sync failed for Deal %s", deal.id)
                deal.write({
                    "sync_status": "failed",
                    "sync_error": str(e),
                })
        return {
            "type": "ir.actions.client",
            "tag": "display_notification",
            "params": {
                "title": _("Retry Sync"),
                "message": _("Đã thực hiện lại quá trình đồng bộ Odoo2."),
                "type": "success",
                "sticky": False,
            },
        }