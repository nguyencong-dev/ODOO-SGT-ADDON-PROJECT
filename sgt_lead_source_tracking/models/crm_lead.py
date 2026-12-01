# -*- coding: utf-8 -*-
from odoo import api, fields, models

class CrmLead(models.Model):
    _inherit = 'crm.lead'

    source_channel = fields.Selection([
        ('facebook', 'Facebook'),
        ('tiktok', 'TikTok'),
        ('website', 'Website'),
        ('event', 'Event'),
        ('hubspot', 'HubSpot'),
        ('referral', 'Referral'),
        ('other', 'Khác'),
    ], string="Kênh nguồn (Channel)", compute="_compute_source_channel", store=True, readonly=False, tracking=True)

    is_won_deal = fields.Boolean(
        string="Deal thành công (Won)",
        compute="_compute_custom_won_stats",
        store=True,
        index=True
    )
    won_revenue = fields.Monetary(
        string="Doanh thu Won",
        currency_field="company_currency",
        compute="_compute_custom_won_stats",
        store=True
    )
    date_won_custom = fields.Date(
        string="Ngày chốt Won",
        compute="_compute_custom_won_stats",
        store=True
    )

    @api.depends('source_id', 'source_id.name', 'x_event')
    def _compute_source_channel(self):
        for lead in self:
            if not lead.source_channel:
                source_name = (lead.source_id.name or '').strip().lower()
                event_val = (lead.x_event or '').strip()
                if 'facebook' in source_name or 'fb' in source_name:
                    lead.source_channel = 'facebook'
                elif 'tiktok' in source_name:
                    lead.source_channel = 'tiktok'
                elif 'web' in source_name or 'google' in source_name or 'landing' in source_name:
                    lead.source_channel = 'website'
                elif 'event' in source_name or 'hội thảo' in source_name or 'expo' in source_name or event_val:
                    lead.source_channel = 'event'
                elif 'hubspot' in source_name:
                    lead.source_channel = 'hubspot'
                elif 'referral' in source_name or 'giới thiệu' in source_name:
                    lead.source_channel = 'referral'
                elif source_name:
                    lead.source_channel = 'other'
                else:
                    lead.source_channel = False

    @api.depends('stage_id', 'stage_id.is_won', 'probability', 'expected_revenue', 'date_closed')
    def _compute_custom_won_stats(self):
        for lead in self:
            is_won = bool(lead.stage_id and lead.stage_id.is_won) or (lead.probability == 100.0)
            lead.is_won_deal = is_won
            lead.won_revenue = lead.expected_revenue if is_won else 0.0
            if is_won:
                lead.date_won_custom = lead.date_closed.date() if lead.date_closed else fields.Date.context_today(lead)
            else:
                lead.date_won_custom = False

