from odoo import fields, models
from odoo.exceptions import UserError

class MatchmakingRecommendationWizard(models.TransientModel):
    _name = "mm.recommendation.wizard"
    _description = "Matchmaking Recommendation Wizard"

    source_partner_id = fields.Many2one(
        "res.partner",
        string="Source Contact",
        required=True,
        readonly=True,
    )
    line_ids = fields.One2many(
        "mm.recommendation.line",
        "wizard_id",
        string="Top 10 Recommendations",
    )
    result_count = fields.Integer(
        string="Matching Contacts",
        compute="_compute_result_count",
    )

    def _compute_result_count(self):
        for wizard in self:
            wizard.result_count = len(wizard.line_ids)

class MatchmakingRecommendationLine(models.TransientModel):
    _name = "mm.recommendation.line"
    _description = "Matchmaking Recommendation Result"
    _order = "rank asc, id asc"

    wizard_id = fields.Many2one(
        "mm.recommendation.wizard",
        required=True,
        ondelete="cascade",
    )
    rank = fields.Integer(string="Rank")
    partner_id = fields.Many2one(
        "res.partner",
        string="Matching Contact",
        required=True,
    )
    score = fields.Integer(string="Score")
    category_score = fields.Integer(string="Category")
    industry_score = fields.Integer(string="Industry")
    event_score = fields.Integer(string="Event")
    type_score = fields.Integer(string="Buyer/Seller")
    country_score = fields.Integer(string="Country")
    details_score = fields.Integer(string="Details")
    reasons = fields.Text(string="Matching Reasons")

    def action_create_matchmaking(self):
        self.ensure_one()
        source = self.wizard_id.source_partner_id
        target = self.partner_id

        if source == target:
            raise UserError("Cannot match a Contact with itself.")

        MatchMaking = self.env["mm.lead"]
        existing = MatchMaking.search([
            "|",
            "&",
            ("partner_id", "=", source.id),
            ("partner_id_2", "=", target.id),
            "&",
            ("partner_id", "=", target.id),
            ("partner_id_2", "=", source.id),
        ], limit=1)

        if existing:
            lead = existing
        else:
            lead = MatchMaking.create({
                "partner_id": source.id,
                "partner_id_2": target.id,
                "user_id": self.env.user.id,
            })

        return {
            "type": "ir.actions.act_window",
            "name": "Match Making",
            "res_model": "mm.lead",
            "res_id": lead.id,
            "view_mode": "form",
            "target": "current",
        }