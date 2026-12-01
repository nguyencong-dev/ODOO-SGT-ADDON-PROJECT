from odoo import fields, models, _
from odoo.exceptions import UserError

class BulkDealWizard(models.TransientModel):
    _name = "sgt.bulk.deal.wizard"
    _description = "Create CRM Deals from Contacts"

    partner_ids = fields.Many2many("res.partner", string="Contacts", required=True)
    deal_name = fields.Char(string="Deal Name", required=True)
    amount = fields.Float(string="Amount", default=0.0)
    notes = fields.Text(string="Notes")
    event = fields.Char(string="Event", required=True)
    event_location = fields.Char(string="Event Location")
    source_id = fields.Many2one("utm.source", string="Source")

    @classmethod
    def _default_partner_ids_from_context(cls, env):
        return env.context.get("active_ids", [])

    def default_get(self, fields_list):
        res = super().default_get(fields_list)
        if "partner_ids" in fields_list:
            active_ids = self.env.context.get("active_ids", [])
            if active_ids:
                res["partner_ids"] = [(6, 0, active_ids)]
        return res

    def action_create_deals(self):
        self.ensure_one()
        if not self.partner_ids:
            raise UserError(_("Bạn phải chọn ít nhất một Contact."))
        created_deal_ids = []
        duplicate_contacts = []
        for partner in self.partner_ids:
            existing_deal = self.env["crm.lead"].search(
                [
                    ("partner_id", "=", partner.id),
                    ("x_event", "=", self.event),
                    ("type", "=", "opportunity"),
                ],
                limit=1,
            )
            if existing_deal:
                duplicate_contacts.append(partner.display_name)
                continue
            deal_vals = {
                "name": self.deal_name,
                "type": "opportunity",
                "partner_id": partner.id,
                "expected_revenue": self.amount,
                "description": self.notes or False,
                "x_event": self.event or False,
                "x_event_location": (self.event_location or False),
                "source_id": (self.source_id.id if self.source_id else False),
            }
            deal = (
                self.env["crm.lead"].with_context(from_bulk_deal_wizard=True).create(deal_vals)
            )
            created_deal_ids.append(deal.id)
        if not created_deal_ids:
            if duplicate_contacts:
                raise UserError(
                    _(
                        "Không tạo Deal mới vì tất cả Contact "
                        "đã có Deal cho Event '%s'.\n\n"
                        "Contacts bị trùng:\n%s"
                    ) % (self.event, "\n".join(duplicate_contacts),)
                )
            raise UserError(_("Không có Deal nào được tạo."))
        return {
            "type": "ir.actions.act_window",
            "name": _("Deals vừa tạo"),
            "res_model": "crm.lead",
            "view_mode": "list,form",
            "domain": [("id", "in", created_deal_ids)],
            "context": {"create": False},
        }