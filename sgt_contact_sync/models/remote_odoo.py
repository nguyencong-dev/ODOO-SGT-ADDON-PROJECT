from odoo import fields, models


class SgtRemoteOdoo(models.Model):
    _name = "sgt.remote.odoo"
    _description = "Remote Odoo Configuration"

    name = fields.Char(required=True)
    url = fields.Char(required=True)
    database = fields.Char(required=True)
    username = fields.Char(required=True)
    password = fields.Char(required=True)
    active = fields.Boolean(default=True)