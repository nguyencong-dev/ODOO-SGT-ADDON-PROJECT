# -*- coding: utf-8 -*-
from odoo import api, fields, models, tools

class CrmLeadSourceReport(models.Model):
    _name = "crm.lead.source.report"
    _description = "Báo cáo Đa chiều Nguồn Khách hàng"
    _auto = False
    _order = "create_date desc"

    name = fields.Char(string="Tên Lead / Deal", readonly=True)
    lead_id = fields.Many2one("crm.lead", string="Lead / Deal", readonly=True)
    type = fields.Selection([
        ('lead', 'Lead'),
        ('opportunity', 'Cơ hội (Deal)')
    ], string="Loại", readonly=True)

    source_id = fields.Many2one("utm.source", string="Nguồn chi tiết", readonly=True)
    source_channel = fields.Selection([
        ('facebook', 'Facebook'),
        ('tiktok', 'TikTok'),
        ('website', 'Website'),
        ('event', 'Event'),
        ('hubspot', 'HubSpot'),
        ('referral', 'Referral'),
        ('other', 'Khác'),
    ], string="Kênh nguồn", readonly=True)

    campaign_id = fields.Many2one("utm.campaign", string="Chiến dịch (Campaign)", readonly=True)
    medium_id = fields.Many2one("utm.medium", string="Kênh tiếp thị (Medium)", readonly=True)
    event_name = fields.Char(string="Sự kiện (Event)", readonly=True)

    user_id = fields.Many2one("res.users", string="Salesperson", readonly=True)
    team_id = fields.Many2one("crm.team", string="Đội ngũ kinh doanh", readonly=True)
    company_id = fields.Many2one("res.company", string="Công ty", readonly=True)
    stage_id = fields.Many2one("crm.stage", string="Giai đoạn (Stage)", readonly=True)
    country_id = fields.Many2one("res.country", string="Quốc gia", readonly=True)
    currency_id = fields.Many2one("res.currency", string="Tiền tệ", readonly=True)

    create_date = fields.Datetime(string="Ngày tạo", readonly=True)
    date_closed = fields.Datetime(string="Ngày đóng / chốt", readonly=True)

    is_won = fields.Boolean(string="Đã chốt Won", readonly=True)
    is_lost = fields.Boolean(string="Thất bại (Lost)", readonly=True)

    lead_count = fields.Integer(string="Số lượng Leads", readonly=True)
    won_count = fields.Integer(string="Số lượng Won", readonly=True)
    lost_count = fields.Integer(string="Số lượng Lost", readonly=True)

    expected_revenue = fields.Monetary(string="Doanh thu dự kiến", currency_field="currency_id", readonly=True)
    won_revenue = fields.Monetary(string="Doanh thu Won", currency_field="currency_id", readonly=True)
    conversion_rate = fields.Float(string="Tỷ lệ Won (%)", readonly=True)

    def init(self):
        tools.drop_view_if_exists(self.env.cr, self._table)
        self.env.cr.execute(f"""
            CREATE OR REPLACE VIEW {self._table} AS (
                SELECT
                    l.id AS id,
                    l.name AS name,
                    l.id AS lead_id,
                    l.type AS type,
                    l.source_id AS source_id,
                    CASE
                        WHEN LOWER(COALESCE(s.name, '')) LIKE '%facebook%' OR LOWER(COALESCE(s.name, '')) LIKE '%fb%' THEN 'facebook'
                        WHEN LOWER(COALESCE(s.name, '')) LIKE '%tiktok%' THEN 'tiktok'
                        WHEN LOWER(COALESCE(s.name, '')) LIKE '%web%' OR LOWER(COALESCE(s.name, '')) LIKE '%google%' THEN 'website'
                        WHEN LOWER(COALESCE(s.name, '')) LIKE '%event%' OR LOWER(COALESCE(s.name, '')) LIKE '%expo%' OR (l.x_event IS NOT NULL AND BTRIM(l.x_event) != '') THEN 'event'
                        WHEN LOWER(COALESCE(s.name, '')) LIKE '%hubspot%' THEN 'hubspot'
                        WHEN LOWER(COALESCE(s.name, '')) LIKE '%referral%' OR LOWER(COALESCE(s.name, '')) LIKE '%giới thiệu%' THEN 'referral'
                        ELSE 'other'
                    END AS source_channel,
                    l.campaign_id AS campaign_id,
                    l.medium_id AS medium_id,
                    COALESCE(NULLIF(BTRIM(l.x_event), ''), 'Không có sự kiện') AS event_name,
                    l.user_id AS user_id,
                    l.team_id AS team_id,
                    l.company_id AS company_id,
                    comp.currency_id AS currency_id,
                    l.stage_id AS stage_id,
                    l.country_id AS country_id,
                    l.create_date AS create_date,
                    l.date_closed AS date_closed,
                    (COALESCE(st.is_won, FALSE) OR l.probability = 100.0) AS is_won,
                    (l.active IS FALSE OR l.lost_reason_id IS NOT NULL) AS is_lost,
                    1 AS lead_count,
                    CASE WHEN (COALESCE(st.is_won, FALSE) OR l.probability = 100.0) THEN 1 ELSE 0 END AS won_count,
                    CASE WHEN (l.active IS FALSE OR l.lost_reason_id IS NOT NULL) THEN 1 ELSE 0 END AS lost_count,
                    COALESCE(l.expected_revenue, 0.0) AS expected_revenue,
                    CASE WHEN (COALESCE(st.is_won, FALSE) OR l.probability = 100.0) THEN COALESCE(l.expected_revenue, 0.0) ELSE 0.0 END AS won_revenue,
                    CASE WHEN (COALESCE(st.is_won, FALSE) OR l.probability = 100.0) THEN 100.0 ELSE 0.0 END AS conversion_rate
                FROM crm_lead l
                LEFT JOIN utm_source s ON l.source_id = s.id
                LEFT JOIN utm_campaign c ON l.campaign_id = c.id
                LEFT JOIN crm_stage st ON l.stage_id = st.id
                LEFT JOIN res_company comp ON l.company_id = comp.id
            )
        """)
