from odoo import api, fields, models, _

class CrmLostCategory(models.Model):
    _name = 'crm.lost.category'
    _description = 'Lost Deal Category'
    _order = 'sequence, id'

    name = fields.Char(string='Category Name', required=True, translate=True)
    code = fields.Char(string='Code', help='Unique identifier for API/matching')
    sequence = fields.Integer(string='Sequence', default=10)
    color = fields.Integer(string='Color Index')
    keywords = fields.Text(
        string='Keywords',
        help='Comma-separated keywords for rule-based matching. Example: đắt, giá, chi phí, budget, expensive'
    )
    description = fields.Text(string='Description')
    active = fields.Boolean(string='Active', default=True)

    lost_lead_count = fields.Integer(
        string='Lost Deals Count',
        compute='_compute_lost_lead_stats'
    )
    lost_amount = fields.Monetary(
        string='Total Lost Revenue',
        currency_field='currency_id',
        compute='_compute_lost_lead_stats'
    )
    currency_id = fields.Many2one(
        'res.currency',
        string='Currency',
        default=lambda self: self.env.company.currency_id
    )

    def _compute_lost_lead_stats(self):
        lead_obj = self.env['crm.lead'].with_context(active_test=False)
        for rec in self:
            leads = lead_obj.search([
                ('lost_category_id', '=', rec.id),
                ('active', '=', False),
                ('probability', '=', 0)
            ])
            rec.lost_lead_count = len(leads)
            rec.lost_amount = sum(leads.mapped('expected_revenue'))

    def action_view_lost_deals(self):
        self.ensure_one()
        action = self.env.ref('crm.crm_lead_action_pipeline').read()[0]
        action['name'] = _('Deals in Category: %s', self.name)
        action['domain'] = [
            ('lost_category_id', '=', self.id),
            ('active', '=', False),
            ('probability', '=', 0)
        ]
        action['context'] = {'default_lost_category_id': self.id, 'search_default_lost': 1}
        action['view_mode'] = 'list,pivot,graph,form'
        return action
