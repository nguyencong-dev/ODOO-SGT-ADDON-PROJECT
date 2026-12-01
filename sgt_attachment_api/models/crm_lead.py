from odoo import api, fields, models

class CrmLead(models.Model):
    _inherit = "crm.lead"

    x_latest_attachment_image = fields.Binary(
        string="Latest Screenshot", compute="_compute_latest_attachment_image",
    )
    x_latest_attachment_name = fields.Char(
        string="Filename", compute="_compute_latest_attachment_image",
    )

    @api.depends()
    def _compute_latest_attachment_image(self):
        Attachment = self.env["ir.attachment"].sudo()
        for lead in self:
            lead.x_latest_attachment_image = False
            lead.x_latest_attachment_name = False
            if not lead.id:
                continue
            attachment = Attachment.search(
                [
                    ("res_model", "=", "crm.lead"),
                    ("res_id", "=", lead.id),
                    ("mimetype", "in", ["image/png", "image/jpeg", "image/webp"]),
                ],
                order="id desc", limit=1,
            )
            if attachment:
                lead.x_latest_attachment_image = attachment.datas
                lead.x_latest_attachment_name = attachment.name