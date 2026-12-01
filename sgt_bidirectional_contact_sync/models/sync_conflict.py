from odoo import fields, models
from odoo.exceptions import UserError


class ContactSyncConflict(models.Model):
    _name = "sgt.contact.sync.conflict"
    _description = "Contact Synchronization Conflict"
    _order = "create_date desc, id desc"

    state_id = fields.Many2one(
        "sgt.contact.sync.state",
        string="Sync State",
        required=True,
        ondelete="cascade",
        index=True,
    )

    partner_id = fields.Many2one(
        "res.partner",
        string="Odoo Contact",
        related="state_id.partner_id",
        store=True,
        readonly=True,
    )

    hubspot_contact_id = fields.Char(
        string="HubSpot Contact ID",
        related="state_id.hubspot_contact_id",
        store=True,
        readonly=True,
    )

    field_name = fields.Char(
        string="Conflicting Field",
        required=True,
    )

    base_value = fields.Text(string="Previous Synced Value",)

    odoo_value = fields.Text(string="Odoo Value",)

    hubspot_value = fields.Text(string="HubSpot Value",)

    status = fields.Selection(
        [
            ("pending", "Pending"),
            ("approved", "Approved"),
            ("resolved", "Resolved"),
        ],
        string="Status",
        default="pending",
        required=True,
        index=True,
    )

    resolution = fields.Selection(
        [
            ("use_odoo", "Use Odoo"),
            ("use_hubspot", "Use HubSpot"),
        ],
        string="Resolution",
    )

    resolved_at = fields.Datetime(string="Resolved At",)

    resolution_note = fields.Text(string="Resolution Note",)

    def action_choose_odoo(self):
        for record in self:
            if record.status != "pending":
                raise UserError(
                    "Only pending conflicts can be approved."
                )

            record.write({
                "resolution": "use_odoo",
                "status": "approved",
            })

        return True

    def action_choose_hubspot(self):
        for record in self:
            if record.status != "pending":
                raise UserError(
                    "Only pending conflicts can be approved."
                )

            record.write({
                "resolution": "use_hubspot",
                "status": "approved",
            })

        return True

    def action_reopen(self):
        for record in self:
            if record.status != "approved":
                raise UserError(
                    "Only approved conflicts can be reopened."
                )

            record.write({
                "resolution": False,
                "status": "pending",
            })

        return True