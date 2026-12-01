# -*- coding: utf-8 -*-
import calendar
from datetime import date, datetime, time
from odoo import api, fields, models, _
from odoo.exceptions import ValidationError, UserError


class SalesKpiPeriod(models.Model):
    _name = 'sales.kpi.period'
    _description = 'Chu kỳ KPI Sales'
    _order = 'period_year desc, sequence asc, name desc'
    _parent_name = 'parent_id'

    name = fields.Char(string='Kỳ KPI', required=True)
    parent_id = fields.Many2one('sales.kpi.period', string='Kỳ Năm', ondelete='cascade', index=True)
    child_ids = fields.One2many('sales.kpi.period', 'parent_id', string='Kỳ con')
    period_year = fields.Integer(string='Năm', index=True)
    period_month = fields.Selection(
        [(str(i), f'Tháng {i:02d}') for i in range(1, 13)],
        string='Tháng',
    )
    sequence = fields.Integer(string='Thứ tự', default=10)


class SalesKpi(models.Model):
    _name = 'sales.kpi'
    _description = 'Quản lý KPI Doanh số Sales'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'period_year desc, period_month desc, rank asc, id desc'

    name = fields.Char(
        string='Tên KPI',
        compute='_compute_name',
        store=True,
        readonly=False,
        tracking=True,
    )
    user_id = fields.Many2one(
        'res.users',
        string='Nhân viên kinh doanh',
        required=True,
        default=lambda self: self.env.user,
        tracking=True,
        index=True,
    )
    team_id = fields.Many2one(
        'crm.team',
        string='Phòng / Đội ngũ',
        related='user_id.sale_team_id',
        store=True,
        readonly=False,
        index=True,
    )
    company_id = fields.Many2one(
        'res.company',
        string='Công ty',
        required=True,
        default=lambda self: self.env.company,
    )
    currency_id = fields.Many2one(
        'res.currency',
        string='Tiền tệ',
        related='company_id.currency_id',
        readonly=True,
    )

    # Chu kỳ KPI
    period_month = fields.Selection(
        [(str(i), f'Tháng {i:02d}') for i in range(1, 13)],
        string='Tháng',
        required=True,
        default=lambda self: str(fields.Date.today().month),
        tracking=True,
        index=True,
    )
    period_year = fields.Integer(
        string='Năm',
        required=True,
        default=lambda self: fields.Date.today().year,
        tracking=True,
        index=True,
    )
    period_id = fields.Many2one(
        'sales.kpi.period',
        string='Chu kỳ áp dụng',
        compute='_compute_period_id',
        store=True,
        index=True,
    )
    date_from = fields.Date(
        string='Từ ngày',
        compute='_compute_dates',
        store=True,
        readonly=False,
    )
    date_to = fields.Date(
        string='Đến ngày',
        compute='_compute_dates',
        store=True,
        readonly=False,
    )

    # Trạng thái quy trình
    state = fields.Selection([
        ('draft', 'Nháp'),
        ('confirmed', 'Đã duyệt'),
        ('closed', 'Đóng kỳ'),
    ], string='Trạng thái', default='draft', required=True, tracking=True)

    # Nhóm Chỉ tiêu (Target)
    target_revenue = fields.Monetary(
        string='Mục tiêu Doanh thu',
        currency_field='currency_id',
        required=True,
        default=0.0,
        tracking=True,
    )
    target_deals = fields.Integer(
        string='Mục tiêu Số Deal',
        required=True,
        default=0,
        tracking=True,
    )

    # Nhóm Thực tế (Actual)
    actual_revenue = fields.Monetary(
        string='Doanh thu Thực tế',
        currency_field='currency_id',
        compute='_compute_actuals',
        store=True,
        tracking=True,
    )
    won_deals = fields.Integer(
        string='Số Deal thành công',
        compute='_compute_actuals',
        store=True,
        tracking=True,
    )
    total_deals = fields.Integer(
        string='Tổng số Deal phụ trách',
        compute='_compute_actuals',
        store=True,
    )

    # Tỷ lệ & Chỉ số đo lường
    revenue_achievement_rate = fields.Float(
        string='% Đạt Doanh thu',
        compute='_compute_rates',
        store=True,
        digits=(16, 2),
        aggregator='avg',
    )
    deal_achievement_rate = fields.Float(
        string='% Đạt Số Deal',
        compute='_compute_rates',
        store=True,
        digits=(16, 2),
        aggregator='avg',
    )
    conversion_rate = fields.Float(
        string='Tỷ lệ Chuyển đổi (%)',
        compute='_compute_rates',
        store=True,
        digits=(16, 2),
        aggregator='avg',
    )

    # Dự báo & Xếp hạng
    forecast_revenue = fields.Monetary(
        string='Dự báo Doanh thu cuối tháng',
        currency_field='currency_id',
        compute='_compute_forecast',
        store=True,
    )
    rank = fields.Integer(
        string='Xếp hạng Toàn công ty',
        compute='_compute_ranking',
        store=True,
    )
    rank_company = fields.Integer(
        string='Hạng Toàn công ty',
        compute='_compute_ranking',
        store=True,
    )
    rank_team = fields.Integer(
        string='Hạng theo Phòng ban',
        compute='_compute_ranking',
        store=True,
    )
    rank_tier = fields.Integer(
        string='Hạng theo Khung (Tier)',
        compute='_compute_ranking',
        store=True,
    )
    revenue_tier = fields.Selection([
        ('tier_a', 'Hạng A: Cao cấp (≥ 70M)'),
        ('tier_b', 'Hạng B: Tiêu chuẩn (50M - 69M)'),
        ('tier_c', 'Hạng C: Cơ bản (< 50M)'),
    ], string='Khung doanh thu (Tier)', compute='_compute_revenue_tier', store=True, index=True)
    kpi_status = fields.Selection([
        ('danger', 'Nguy cơ cao (< 60%)'),
        ('warning', 'Cần tăng tốc (60% - 79%)'),
        ('on_track', 'Tiến độ tốt (80% - 99%)'),
        ('achieved', 'Đạt chỉ tiêu (100% - 119%)'),
        ('exceeded', 'Vượt chỉ tiêu (>= 120%)'),
    ], string='Đánh giá KPI', compute='_compute_rates', store=True)

    # Smart Buttons & Ghi chú
    sale_order_count = fields.Integer(string='Số đơn hàng', compute='_compute_counts')
    crm_lead_count = fields.Integer(string='Số Lead / Cơ hội', compute='_compute_counts')
    note = fields.Html(string='Nhận xét & Kế hoạch hành động')
    color = fields.Integer(string='Màu hiển thị', compute='_compute_color', store=True)

    _user_month_year_uniq = models.Constraint(
        'unique(user_id, period_month, period_year, company_id)',
        'Nhân viên này đã có bản ghi KPI cho tháng được chọn trong cùng công ty!',
    )

    @api.constrains('target_revenue', 'target_deals')
    def _check_targets(self):
        for rec in self:
            if rec.target_revenue < 0:
                raise ValidationError(_('Mục tiêu doanh thu không thể là số âm!'))
            if rec.target_deals < 0:
                raise ValidationError(_('Mục tiêu số deal không thể là số âm!'))

    @api.depends('user_id', 'period_month', 'period_year')
    def _compute_name(self):
        for rec in self:
            user_name = rec.user_id.name or _('Chưa phân bổ')
            month_str = f"T{int(rec.period_month):02d}" if rec.period_month else ''
            year_str = str(rec.period_year) if rec.period_year else ''
            rec.name = f"KPI {month_str}/{year_str} - {user_name}"

    @api.depends('period_month', 'period_year')
    def _compute_dates(self):
        for rec in self:
            if rec.period_month and rec.period_year:
                try:
                    m = int(rec.period_month)
                    y = int(rec.period_year)
                    _, last_day = calendar.monthrange(y, m)
                    rec.date_from = date(y, m, 1)
                    rec.date_to = date(y, m, last_day)
                except Exception:
                    rec.date_from = False
                    rec.date_to = False
            else:
                rec.date_from = False
                rec.date_to = False

    @api.depends('period_month', 'period_year')
    def _compute_period_id(self):
        Period = self.env['sales.kpi.period']
        for rec in self:
            if rec.period_month and rec.period_year:
                year_name = f"Năm {rec.period_year}"
                year_period = Period.search([('name', '=', year_name), ('parent_id', '=', False)], limit=1)
                if not year_period:
                    year_period = Period.create({
                        'name': year_name,
                        'period_year': rec.period_year,
                        'sequence': 1,
                    })

                month_num = int(rec.period_month)
                month_name = f"Tháng {month_num:02d}/{rec.period_year}"
                month_period = Period.search([
                    ('parent_id', '=', year_period.id),
                    ('period_month', '=', rec.period_month),
                    ('period_year', '=', rec.period_year),
                ], limit=1)
                if not month_period:
                    month_period = Period.create({
                        'name': month_name,
                        'parent_id': year_period.id,
                        'period_year': rec.period_year,
                        'period_month': rec.period_month,
                        'sequence': 100 - month_num,
                    })
                rec.period_id = month_period.id
            else:
                rec.period_id = False

    @api.depends('user_id', 'date_from', 'date_to', 'company_id')
    def _compute_actuals(self):
        SaleOrder = self.env['sale.order']
        CrmLead = self.env['crm.lead']

        for rec in self:
            if not rec.user_id or not rec.date_from or not rec.date_to:
                rec.actual_revenue = 0.0
                rec.won_deals = 0
                rec.total_deals = 0
                continue

            dt_from = datetime.combine(rec.date_from, time.min)
            dt_to = datetime.combine(rec.date_to, time.max)

            # 1. Doanh thu từ Đơn bán hàng đã xác nhận
            order_domain = [
                ('user_id', '=', rec.user_id.id),
                ('state', 'in', ['sale', 'done']),
                ('date_order', '>=', dt_from),
                ('date_order', '<=', dt_to),
            ]
            if rec.company_id:
                order_domain.append(('company_id', '=', rec.company_id.id))

            orders = SaleOrder.search(order_domain)
            order_revenue = sum(orders.mapped('amount_total'))

            # 2. Số deal thành công (Won) từ CRM Lead
            lead_base_domain = [
                ('user_id', '=', rec.user_id.id),
            ]
            if rec.company_id:
                lead_base_domain.append(('company_id', '=', rec.company_id.id))

            won_domain = lead_base_domain + [
                '|',
                ('stage_id.is_won', '=', True),
                ('probability', '=', 100),
                '|',
                '&', ('date_closed', '>=', dt_from), ('date_closed', '<=', dt_to),
                '&', ('date_closed', '=', False), '&', ('create_date', '>=', dt_from), ('create_date', '<=', dt_to),
            ]
            won_leads = CrmLead.search(won_domain)
            rec.won_deals = len(won_leads)

            # Doanh thu thực tế: ưu tiên lấy từ Sale Order, nếu chưa có Sale Order thì lấy từ Doanh thu kỳ vọng của CRM Lead Won
            lead_revenue = sum(won_leads.mapped('expected_revenue'))
            rec.actual_revenue = order_revenue if order_revenue > 0 else lead_revenue

            # 3. Tổng số deals phụ trách trong kỳ
            total_domain = lead_base_domain + [
                ('create_date', '>=', dt_from),
                ('create_date', '<=', dt_to),
            ]
            total_leads = CrmLead.search(total_domain)
            rec.total_deals = max(len(total_leads), rec.won_deals)

    @api.depends('actual_revenue', 'target_revenue', 'won_deals', 'target_deals', 'total_deals')
    def _compute_rates(self):
        for rec in self:
            # Tỷ lệ đạt doanh thu
            if rec.target_revenue > 0:
                rec.revenue_achievement_rate = (rec.actual_revenue / rec.target_revenue) * 100.0
            else:
                rec.revenue_achievement_rate = 100.0 if rec.actual_revenue > 0 else 0.0

            # Tỷ lệ đạt số deal
            if rec.target_deals > 0:
                rec.deal_achievement_rate = (rec.won_deals / rec.target_deals) * 100.0
            else:
                rec.deal_achievement_rate = 100.0 if rec.won_deals > 0 else 0.0

            # Tỷ lệ chuyển đổi deal
            if rec.total_deals > 0:
                rec.conversion_rate = (rec.won_deals / rec.total_deals) * 100.0
            else:
                rec.conversion_rate = 0.0

            # Trạng thái KPI
            rate = rec.revenue_achievement_rate
            if rate < 60.0:
                rec.kpi_status = 'danger'
            elif 60.0 <= rate < 80.0:
                rec.kpi_status = 'warning'
            elif 80.0 <= rate < 100.0:
                rec.kpi_status = 'on_track'
            elif 100.0 <= rate < 120.0:
                rec.kpi_status = 'achieved'
            else:
                rec.kpi_status = 'exceeded'

    @api.depends('kpi_status')
    def _compute_color(self):
        color_map = {
            'danger': 1,    # Đỏ
            'warning': 3,   # Vàng cam
            'on_track': 4,  # Xanh dương
            'achieved': 10, # Xanh lá
            'exceeded': 9,  # Tím đậm
        }
        for rec in self:
            rec.color = color_map.get(rec.kpi_status, 0)

    @api.depends('actual_revenue', 'date_from', 'date_to', 'user_id', 'company_id')
    def _compute_forecast(self):
        today = fields.Date.today()
        CrmLead = self.env['crm.lead']
        for rec in self:
            if not rec.date_from or not rec.date_to:
                rec.forecast_revenue = 0.0
                continue

            if today < rec.date_from:
                rec.forecast_revenue = 0.0
                continue
            elif today > rec.date_to:
                rec.forecast_revenue = rec.actual_revenue
                continue

            total_days = max((rec.date_to - rec.date_from).days + 1, 1)
            days_passed = max((today - rec.date_from).days + 1, 1)

            # 1. Run-rate forecast
            daily_avg = rec.actual_revenue / days_passed
            run_rate = daily_avg * total_days

            # 2. Pipeline weighted forecast
            dt_from = datetime.combine(rec.date_from, time.min)
            dt_to = datetime.combine(rec.date_to, time.max)
            lead_domain = [
                ('user_id', '=', rec.user_id.id),
                ('probability', '>', 0),
                ('probability', '<', 100),
                ('stage_id.is_won', '=', False),
                ('date_deadline', '>=', rec.date_from),
                ('date_deadline', '<=', rec.date_to),
            ]
            if rec.company_id:
                lead_domain.append(('company_id', '=', rec.company_id.id))

            open_leads = CrmLead.search(lead_domain)
            weighted_pipeline = sum(
                (lead.expected_revenue or 0.0) * (lead.probability or 0.0) / 100.0
                for lead in open_leads
            )
            pipeline_forecast = rec.actual_revenue + weighted_pipeline

            rec.forecast_revenue = max(run_rate, pipeline_forecast)

    @api.depends('target_revenue')
    def _compute_revenue_tier(self):
        for rec in self:
            target = rec.target_revenue or 0.0
            if target >= 70_000_000:
                rec.revenue_tier = 'tier_a'
            elif target >= 50_000_000:
                rec.revenue_tier = 'tier_b'
            else:
                rec.revenue_tier = 'tier_c'

    @api.depends('revenue_achievement_rate', 'actual_revenue', 'period_month', 'period_year', 'team_id', 'revenue_tier')
    def _compute_ranking(self):
        periods = {(rec.period_year, rec.period_month) for rec in self if rec.period_year and rec.period_month}
        for year, month in periods:
            all_kpis = self.search([
                ('period_year', '=', year),
                ('period_month', '=', month),
            ], order='revenue_achievement_rate desc, actual_revenue desc, id asc')

            # 1. Hạng toàn công ty
            for index, kpi in enumerate(all_kpis, start=1):
                kpi.rank = index
                kpi.rank_company = index

            # 2. Hạng theo Phòng ban (Mode 1)
            for team in all_kpis.mapped('team_id'):
                team_kpis = all_kpis.filtered(lambda k: k.team_id == team)
                for index, kpi in enumerate(team_kpis, start=1):
                    kpi.rank_team = index

            for kpi in all_kpis.filtered(lambda k: not k.team_id):
                kpi.rank_team = kpi.rank_company

            # 3. Hạng theo Khung doanh thu Tier (Mode 2)
            for tier in set(all_kpis.mapped('revenue_tier')):
                tier_kpis = all_kpis.filtered(lambda k: k.revenue_tier == tier)
                for index, kpi in enumerate(tier_kpis, start=1):
                    kpi.rank_tier = index

    def _compute_counts(self):
        SaleOrder = self.env['sale.order']
        CrmLead = self.env['crm.lead']
        for rec in self:
            if rec.user_id and rec.date_from and rec.date_to:
                dt_from = datetime.combine(rec.date_from, time.min)
                dt_to = datetime.combine(rec.date_to, time.max)

                order_domain = [
                    ('user_id', '=', rec.user_id.id),
                    ('state', 'in', ['sale', 'done']),
                    ('date_order', '>=', dt_from),
                    ('date_order', '<=', dt_to),
                ]
                if rec.company_id:
                    order_domain.append(('company_id', '=', rec.company_id.id))
                rec.sale_order_count = SaleOrder.search_count(order_domain)

                lead_domain = [
                    ('user_id', '=', rec.user_id.id),
                    '|',
                    '&', ('create_date', '>=', dt_from), ('create_date', '<=', dt_to),
                    '&', ('date_closed', '>=', dt_from), ('date_closed', '<=', dt_to),
                ]
                if rec.company_id:
                    lead_domain.append(('company_id', '=', rec.company_id.id))
                rec.crm_lead_count = CrmLead.search_count(lead_domain)
            else:
                rec.sale_order_count = 0
                rec.crm_lead_count = 0

    # Action buttons
    def action_confirm(self):
        self.write({'state': 'confirmed'})
        self.message_post(body=_("Kế hoạch KPI đã được phê duyệt."))

    def action_draft(self):
        self.write({'state': 'draft'})
        self.message_post(body=_("Kế hoạch KPI đã được chuyển về trạng thái Nháp."))

    def action_close(self):
        self.write({'state': 'closed'})
        self.message_post(body=_("Kỳ KPI đã chính thức được đóng."))

    def action_recompute_kpi(self):
        for rec in self:
            rec._compute_dates()
            rec._compute_period_id()
            rec._compute_actuals()
            rec._compute_rates()
            rec._compute_revenue_tier()
            rec._compute_forecast()
        self._compute_ranking()
        return True

    def action_view_sale_orders(self):
        self.ensure_one()
        dt_from = datetime.combine(self.date_from, time.min)
        dt_to = datetime.combine(self.date_to, time.max)
        order_domain = [
            ('user_id', '=', self.user_id.id),
            ('state', 'in', ['sale', 'done']),
            ('date_order', '>=', dt_from),
            ('date_order', '<=', dt_to),
        ]
        if self.company_id:
            order_domain.append(('company_id', '=', self.company_id.id))
        return {
            'name': _('Đơn hàng: %s (Tháng %s/%s)') % (self.user_id.name, self.period_month, self.period_year),
            'type': 'ir.actions.act_window',
            'res_model': 'sale.order',
            'view_mode': 'list,form',
            'domain': order_domain,
            'context': {'default_user_id': self.user_id.id},
        }

    def action_view_crm_leads(self):
        self.ensure_one()
        dt_from = datetime.combine(self.date_from, time.min)
        dt_to = datetime.combine(self.date_to, time.max)
        lead_domain = [
            ('user_id', '=', self.user_id.id),
            '|',
            '&', ('create_date', '>=', dt_from), ('create_date', '<=', dt_to),
            '&', ('date_closed', '>=', dt_from), ('date_closed', '<=', dt_to),
        ]
        if self.company_id:
            lead_domain.append(('company_id', '=', self.company_id.id))
        return {
            'name': _('Cơ hội / Leads: %s (Tháng %s/%s)') % (self.user_id.name, self.period_month, self.period_year),
            'type': 'ir.actions.act_window',
            'res_model': 'crm.lead',
            'view_mode': 'list,form',
            'domain': lead_domain,
            'context': {'default_user_id': self.user_id.id},
        }

    @api.model
    def cron_recompute_and_alert(self):
        """Cron job chạy định kỳ tự động cập nhật số liệu và cảnh báo nguy cơ trễ KPI"""
        today = fields.Date.today()
        current_month = str(today.month)
        current_year = today.year

        kpis = self.search([
            ('period_month', '=', current_month),
            ('period_year', '=', current_year),
            ('state', 'in', ['draft', 'confirmed']),
        ])
        if kpis:
            kpis.action_recompute_kpi()

        # Nếu đã qua ngày 20 mà tỷ lệ đạt doanh số < 70% thì tạo activity nhắc nhở
        if today.day >= 20:
            for kpi in kpis.filtered(lambda k: k.revenue_achievement_rate < 70.0):
                existing_act = self.env['mail.activity'].search([
                    ('res_id', '=', kpi.id),
                    ('res_model', '=', 'sales.kpi'),
                    ('user_id', '=', kpi.user_id.id),
                ], limit=1)
                if not existing_act:
                    kpi.activity_schedule(
                        'mail.mail_activity_data_todo',
                        summary=_('Cảnh báo nguy cơ không đạt KPI Tháng %s') % kpi.period_month,
                        note=_('Tiến độ doanh số hiện tại mới đạt %.1f%% / mục tiêu %s %s. Hãy tích cực bám sát và chốt các deal tiềm năng!') % (
                            kpi.revenue_achievement_rate,
                            f"{kpi.target_revenue:,.0f}",
                            kpi.currency_id.symbol or ''
                        ),
                        user_id=kpi.user_id.id,
                    )

