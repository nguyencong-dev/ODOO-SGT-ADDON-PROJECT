from odoo import fields, models

class ResPartner(models.Model):
    _inherit = "res.partner"

    mm_product_category = fields.Char(
        string="Product Category",
        help="Separate categories using commas.",
    )
    mm_product_details = fields.Text(string="Product Details")
    mm_event = fields.Char(string="Event")
    mm_type_contact = fields.Selection(
        [("buyer", "Buyer"), ("seller", "Seller")],
        string="Contact Type",
    )

    def action_find_matching_companies(self):
        self.ensure_one()
        scoring = self.env["mm.scoring.service"]
        recommendations = scoring.recommend(self.id, limit=10)
        lines = []

        for index, item in enumerate(recommendations, start=1):
            breakdown = item["breakdown"]
            lines.append((0, 0, {
                "rank": index,
                "partner_id": item["partner_id"],
                "score": item["score"],
                "category_score": breakdown["category"],
                "industry_score": breakdown["industry"],
                "event_score": breakdown["event"],
                "type_score": breakdown["contact_type"],
                "country_score": breakdown["country"],
                "details_score": breakdown["product_details"],
                "reasons": "\n".join(item["reasons"]),
            }))

        wizard = self.env["mm.recommendation.wizard"].create({
            "source_partner_id": self.id,
            "line_ids": lines,
        })
        view = self.env.ref(
            "sgt_matchmaking_scoring.view_mm_recommendation_wizard_form"
        )

        return {
            "type": "ir.actions.act_window",
            "name": "Top 10 Matching Companies",
            "res_model": "mm.recommendation.wizard",
            "res_id": wizard.id,
            "view_mode": "form",
            "views": [(view.id, "form")],
            "target": "new",
        }