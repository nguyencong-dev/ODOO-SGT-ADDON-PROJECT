# -*- coding: utf-8 -*-
from odoo import api, fields, models

class UtmCampaign(models.Model):
    _inherit = 'utm.campaign'

    cost = fields.Monetary(
        string="Chi phí thực tế (Cost)",
        currency_field="currency_id",
        default=0.0,
        groups="sales_team.group_sale_manager",
        help="Tổng chi phí thực tế đã chi trả cho chiến dịch tiếp thị này."
    )
    budget = fields.Monetary(
        string="Ngân sách dự kiến (Budget)",
        currency_field="currency_id",
        default=0.0,
        groups="sales_team.group_sale_manager",
        help="Ngân sách dự toán cho chiến dịch."
    )
    event_name = fields.Char(string="Tên sự kiện / Event liên quan")
    source_id = fields.Many2one('utm.source', string="Nguồn chính (Primary Source)")

    lead_ids = fields.One2many('crm.lead', 'campaign_id', string="Danh sách Leads")
    lead_count = fields.Integer(string="Tổng Leads", compute="_compute_campaign_metrics", store=True)
    won_count = fields.Integer(string="Won Deals", compute="_compute_campaign_metrics", store=True)
    lost_count = fields.Integer(string="Lost Deals", compute="_compute_campaign_metrics", store=True)
    won_revenue = fields.Monetary(
        string="Doanh thu Won",
        currency_field="currency_id",
        compute="_compute_campaign_metrics",
        store=True
    )
    expected_revenue = fields.Monetary(
        string="Doanh thu dự kiến",
        currency_field="currency_id",
        compute="_compute_campaign_metrics",
        store=True
    )
    conversion_rate = fields.Float(
        string="Tỷ lệ chuyển đổi (%)",
        compute="_compute_campaign_metrics",
        store=True,
        help="Won Deals / Tổng Leads * 100%"
    )
    cpl = fields.Monetary(
        string="CPL (Cost / Lead)",
        currency_field="currency_id",
        compute="_compute_campaign_metrics",
        store=True,
        groups="sales_team.group_sale_manager",
        help="Chi phí trung bình trên mỗi Lead thu được"
    )
    cac = fields.Monetary(
        string="CAC (Cost / Won)",
        currency_field="currency_id",
        compute="_compute_campaign_metrics",
        store=True,
        groups="sales_team.group_sale_manager",
        help="Chi phí thực tế để chốt được 1 khách hàng thành công (Won)"
    )
    roi = fields.Float(
        string="ROI (%)",
        compute="_compute_campaign_metrics",
        store=True,
        groups="sales_team.group_sale_manager",
        help="Tỷ suất sinh lời: ((Doanh thu Won - Chi phí) / Chi phí) * 100%"
    )

    @api.depends('cost', 'lead_ids', 'lead_ids.stage_id', 'lead_ids.stage_id.is_won', 'lead_ids.probability', 'lead_ids.expected_revenue', 'lead_ids.active', 'lead_ids.lost_reason_id')
    def _compute_campaign_metrics(self):
        for campaign in self:
            leads = campaign.lead_ids
            total_leads = len(leads)
            won_leads = leads.filtered(lambda l: (l.stage_id and l.stage_id.is_won) or l.probability == 100.0)
            lost_leads = leads.filtered(lambda l: (not l.active) or bool(l.lost_reason_id))

            won_count = len(won_leads)
            lost_count = len(lost_leads)
            won_rev = sum(won_leads.mapped('expected_revenue'))
            exp_rev = sum(leads.mapped('expected_revenue'))

            campaign.lead_count = total_leads
            campaign.won_count = won_count
            campaign.lost_count = lost_count
            campaign.won_revenue = won_rev
            campaign.expected_revenue = exp_rev

            # Conversion Rate
            campaign.conversion_rate = round((won_count / total_leads * 100.0), 2) if total_leads > 0 else 0.0

            # CPL (Cost per Lead)
            campaign.cpl = round((campaign.cost / total_leads), 2) if total_leads > 0 else 0.0

            # CAC (Cost per Acquisition / Won)
            campaign.cac = round((campaign.cost / won_count), 2) if won_count > 0 else 0.0

            # ROI (%)
            if campaign.cost > 0:
                campaign.roi = round(((won_rev - campaign.cost) / campaign.cost * 100.0), 2)
            else:
                campaign.roi = 0.0

    def action_view_leads(self):
        self.ensure_one()
        action = self.env["ir.actions.actions"]._for_xml_id("crm.crm_lead_all_leads")
        action['domain'] = [('campaign_id', '=', self.id)]
        action['context'] = {'default_campaign_id': self.id}
        return action

    def action_view_won_deals(self):
        self.ensure_one()
        action = self.env["ir.actions.actions"]._for_xml_id("crm.crm_lead_all_leads")
        action['domain'] = [('campaign_id', '=', self.id), '|', ('stage_id.is_won', '=', True), ('probability', '=', 100.0)]
        action['context'] = {'default_campaign_id': self.id}
        return action
