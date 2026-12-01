from odoo import fields, models

class ContactSyncState(models.Model):
    _name = "sgt.contact.sync.state"
    _description = "Contact Synchronization State"
    _rec_name = "hubspot_contact_id"
    _order = "id desc"

    partner_id = fields.Many2one(
        "res.partner",
        string="Odoo Contact",
        required=True,
        ondelete="cascade",
        index=True,
    )
    hubspot_contact_id = fields.Char(
        string="HubSpot Contact ID",
        required=True,
        index=True,
    )
    base_snapshot = fields.Text(
        string="Last Synced Snapshot (JSON)",
        required=True,
        default="{}",
    )
    odoo_last_modified = fields.Datetime(string="Odoo Last Modified")
    hubspot_last_modified = fields.Datetime(string="HubSpot Last Modified")
    last_sync_at = fields.Datetime(string="Last Successful Sync")
    last_error = fields.Text(string="Last Sync Error")
    conflict_ids = fields.One2many(
        "sgt.contact.sync.conflict",
        "state_id",
        string="Conflicts",
    )

    _partner_unique = models.Constraint(
        "UNIQUE(partner_id)",
        "Each Odoo Contact can have only one sync state.",
    )
    _hubspot_contact_unique = models.Constraint(
        "UNIQUE(hubspot_contact_id)",
        "Each HubSpot Contact ID must be unique.",
    )