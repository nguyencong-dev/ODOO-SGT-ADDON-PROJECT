from odoo import fields, models

class ResPartner(models.Model):
    _inherit = "res.partner"

    mm_lead_count = fields.Integer(
        string="Match Making",
        compute="_compute_mm_lead_count",
    )

    def _compute_mm_lead_count(self):
        MatchMaking = self.env["mm.lead"]
        for partner in self:
            partner.mm_lead_count = MatchMaking.search_count([
                "|",
                ("partner_id", "=", partner.id),
                ("partner_id_2", "=", partner.id),
            ])

    def action_view_mm_leads(self):
        self.ensure_one()
        action = self.env.ref("sgt_matchmaking.action_mm_lead").read()[0]
        action["domain"] = [
            "|",
            ("partner_id", "=", self.id),
            ("partner_id_2", "=", self.id),
        ]
        action["context"] = {"default_partner_id": self.id}
        return action