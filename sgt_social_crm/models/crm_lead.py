from odoo import fields, models

class CrmLead(models.Model):
    _inherit = "crm.lead"

    x_social_platform = fields.Selection(
        [("facebook", "Facebook"), ("tiktok", "TikTok")],
        string="Social Platform",
    )
    x_social_profile_name = fields.Char(string="Social Profile Name")
    x_social_profile_url = fields.Char(string="Social Profile URL")
    x_social_post_url = fields.Char(string="Social Post URL")
    x_social_page_url = fields.Char(string="Social Page URL")
    x_social_post_text = fields.Text(string="Social Post Text")