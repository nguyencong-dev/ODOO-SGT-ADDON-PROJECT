from odoo import models, fields


class MatchMakingStage(models.Model):
    _name = "mm.stage"
    _description = "Match Making Stage"
    _order = "sequence, id"
    name = fields.Char(string="Stage Name",required=True,)
    sequence = fields.Integer(string="Sequence",default=10,)
    fold = fields.Boolean(string="Fold in Kanban",default=False,)