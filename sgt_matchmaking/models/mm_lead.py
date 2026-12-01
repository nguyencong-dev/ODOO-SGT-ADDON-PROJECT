from odoo import api, fields, models
from odoo.exceptions import ValidationError

class MatchMakingLead(models.Model):
    _name = "mm.lead"
    _description = "Match Making Lead"
    _order = "id desc"

    name = fields.Char(
        string="Match Making Name",
        readonly=True,
        copy=False,
        default="New",
    )
    partner_id = fields.Many2one(
        "res.partner",
        string="Company / Contact A",
        required=True,
        ondelete="restrict",
    )
    partner_id_2 = fields.Many2one(
        "res.partner",
        string="Company / Contact B",
        required=True,
        ondelete="restrict",
    )
    email_1 = fields.Char(
        string="Email A",
        related="partner_id.email",
        store=True,
        readonly=True,
    )
    phone_1 = fields.Char(
        string="Phone A",
        related="partner_id.phone",
        store=True,
        readonly=True,
    )
    email_2 = fields.Char(
        string="Email B",
        related="partner_id_2.email",
        store=True,
        readonly=True,
    )
    phone_2 = fields.Char(
        string="Phone B",
        related="partner_id_2.phone",
        store=True,
        readonly=True,
    )
    stage_id = fields.Many2one(
        "mm.stage",
        string="Stage",
        required=True,
        default=lambda self: self.env["mm.stage"].search(
            [],
            order="sequence, id",
            limit=1,
        ),
        group_expand="_group_expand_stage_id",
    )
    user_id = fields.Many2one(
        "res.users",
        string="Salesperson",
        default=lambda self: self.env.user,
    )

    @api.model
    def _group_expand_stage_id(self, stages, domain):
        return self.env["mm.stage"].search([], order="sequence, id")

    @api.constrains("partner_id", "partner_id_2")
    def _check_different_partners(self):
        for record in self:
            if record.partner_id == record.partner_id_2:
                raise ValidationError("Company A and Company B must be different.")

    def _make_mm_name(self):
        self.ensure_one()
        return (
            f"MM{self.id} "
            f"{self.partner_id.name} "
            f"{self.partner_id_2.name} "
            f"XSGT"
        )

    @api.model_create_multi
    def create(self, vals_list):
        records = super().create(vals_list)
        for record in records:
            record.with_context(skip_mm_name=True).write({
                "name": record._make_mm_name(),
            })
        return records

    def write(self, vals):
        result = super().write(vals)
        if (
            not self.env.context.get("skip_mm_name")
            and ("partner_id" in vals or "partner_id_2" in vals)
        ):
            for record in self:
                record.with_context(skip_mm_name=True).write({
                    "name": record._make_mm_name(),
                })
        return result