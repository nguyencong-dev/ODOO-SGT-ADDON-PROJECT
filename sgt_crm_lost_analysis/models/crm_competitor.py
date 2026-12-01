from odoo import api, fields, models, _

class CrmCompetitor(models.Model):
    _name = 'crm.competitor'
    _description = 'CRM Competitor'
    _order = 'name'

    name = fields.Char(string='Competitor Name', required=True, translate=True)
    website = fields.Char(string='Website')
    contact_info = fields.Char(string='Contact / Representative')
    strengths = fields.Text(string='Strengths / Điểm mạnh')
    weaknesses = fields.Text(string='Weaknesses / Điểm yếu')
    notes = fields.Text(string='Notes / Ghi chú')
    active = fields.Boolean(string='Active', default=True)

    lost_lead_count = fields.Integer(
        string='Lost Deals Count',
        compute='_compute_lost_lead_stats',
        help='Total number of deals lost to this competitor.'
    )
    lost_amount = fields.Monetary(
        string='Total Lost Revenue',
        currency_field='currency_id',
        compute='_compute_lost_lead_stats',
        help='Total estimated revenue lost to this competitor.'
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
                ('competitor_id', '=', rec.id),
                ('active', '=', False),
                ('probability', '=', 0)
            ])
            rec.lost_lead_count = len(leads)
            rec.lost_amount = sum(leads.mapped('expected_revenue'))

    def action_view_lost_deals(self):
        self.ensure_one()
        action = self.env.ref('crm.crm_lead_action_pipeline').read()[0]
        action['name'] = _('Deals Lost to %s', self.name)
        action['domain'] = [
            ('competitor_id', '=', self.id),
            ('active', '=', False),
            ('probability', '=', 0)
        ]
        action['context'] = {'default_competitor_id': self.id, 'search_default_lost': 1}
        action['view_mode'] = 'list,pivot,graph,form'
        return action
