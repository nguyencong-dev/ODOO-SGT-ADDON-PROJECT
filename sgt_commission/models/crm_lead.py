# -*- coding: utf-8 -*-
from odoo import api, fields, models, _
from odoo.exceptions import UserError


class CrmLead(models.Model):
    _inherit = 'crm.lead'

    commission_plan_id = fields.Many2one(
        'commission.plan',
        string='Chính sách hoa hồng',
        compute='_compute_commission_plan_id',
        store=True,
        readonly=False,
        help='Chính sách hoa hồng áp dụng cho cơ hội này. Tự động nhận diện từ User hoặc Team nếu để trống.',
    )
    commission_record_ids = fields.One2many(
        'commission.record',
        'deal_id',
        string='Bản ghi hoa hồng',
    )
    commission_count = fields.Integer(
        string='Số lượng hoa hồng',
        compute='_compute_commission_info',
    )
    commission_total = fields.Monetary(
        string='Tổng tiền hoa hồng',
        compute='_compute_commission_info',
        currency_field='company_currency',
    )
    commission_status = fields.Selection([
        ('none', 'Chưa có'),
        ('draft', 'Dự thảo'),
        ('approved', 'Đã duyệt'),
        ('paid', 'Đã chi trả'),
        ('cancel', 'Đã hủy'),
    ], string='Trạng thái hoa hồng', compute='_compute_commission_info')

    @api.depends('user_id', 'team_id', 'company_id')
    def _compute_commission_plan_id(self):
        for lead in self:
            if not lead.commission_plan_id:
                lead.commission_plan_id = lead._get_applicable_commission_plan()

    @api.depends('commission_record_ids.commission_value', 'commission_record_ids.state')
    def _compute_commission_info(self):
        for lead in self:
            records = lead.commission_record_ids.filtered(lambda r: r.state != 'cancel')
            lead.commission_count = len(records)
            lead.commission_total = sum(records.mapped('commission_value'))
            if not records:
                lead.commission_status = 'none'
            elif any(r.state == 'draft' for r in records):
                lead.commission_status = 'draft'
            elif any(r.state == 'approved' for r in records):
                lead.commission_status = 'approved'
            elif all(r.state == 'paid' for r in records):
                lead.commission_status = 'paid'
            else:
                lead.commission_status = 'cancel'

    def _get_applicable_commission_plan(self):
        """Tìm chính sách hoa hồng phù hợp nhất cho Lead."""
        self.ensure_one()
        Plan = self.env['commission.plan']

        # 1. Từ cấu hình riêng của User nếu có
        if hasattr(self.user_id, 'commission_plan_id') and self.user_id.commission_plan_id:
            return self.user_id.commission_plan_id

        # 2. Từ cấu hình riêng của Sales Team nếu có
        if hasattr(self.team_id, 'commission_plan_id') and self.team_id.commission_plan_id:
            return self.team_id.commission_plan_id

        # 3. Tìm chính sách áp dụng theo user
        if self.user_id:
            user_plan = Plan.search([
                ('active', '=', True),
                ('company_id', '=', self.company_id.id),
                ('trigger_event', 'in', ('deal_won', 'both')),
                ('apply_to', '=', 'user'),
                ('user_ids', 'in', [self.user_id.id]),
            ], limit=1)
            if user_plan:
                return user_plan

        # 4. Tìm chính sách áp dụng theo team
        if self.team_id:
            team_plan = Plan.search([
                ('active', '=', True),
                ('company_id', '=', self.company_id.id),
                ('trigger_event', 'in', ('deal_won', 'both')),
                ('apply_to', '=', 'team'),
                ('team_ids', 'in', [self.team_id.id]),
            ], limit=1)
            if team_plan:
                return team_plan

        # 5. Chính sách chung toàn công ty
        general_plan = Plan.search([
            ('active', '=', True),
            ('company_id', '=', self.company_id.id),
            ('trigger_event', 'in', ('deal_won', 'both')),
            ('apply_to', '=', 'all'),
        ], limit=1)
        return general_plan or False

    def action_set_won_rainbowman(self):
        res = super().action_set_won_rainbowman()
        self._auto_create_deal_commission()
        return res

    def write(self, vals):
        # Lưu lại trạng thái stage trước khi write
        prev_stages = {lead.id: lead.stage_id.is_won for lead in self}
        res = super().write(vals)

        # Kiểm tra nếu stage vừa được đổi sang is_won = True
        if not self.env.context.get('skip_auto_commission'):
            for lead in self:
                was_won = prev_stages.get(lead.id, False)
                is_won = lead.stage_id.is_won or (lead.probability == 100)
                if not was_won and is_won:
                    lead._auto_create_deal_commission()
        return res

    def _auto_create_deal_commission(self):
        """Tự động tính và tạo bản ghi hoa hồng khi Deal chuyển sang Won."""
        for lead in self:
            if not lead.user_id:
                continue

            # Kiểm tra chống tính trùng (Anti-duplication)
            existing = self.env['commission.record'].search([
                ('source_type', '=', 'crm_lead'),
                ('deal_id', '=', lead.id),
                ('salesperson_id', '=', lead.user_id.id),
                ('state', '!=', 'cancel'),
            ], limit=1)
            if existing:
                continue

            plan = lead.commission_plan_id or lead._get_applicable_commission_plan()
            if not plan or plan.trigger_event not in ('deal_won', 'both'):
                continue

            base_amount = lead.expected_revenue or 0.0
            if base_amount <= 0:
                continue

            calc_res = plan.calculate_commission(lead.user_id, base_amount)
            if calc_res.get('commission_value', 0) > 0 or calc_res.get('commission_rate', 0) > 0:
                record = self.env['commission.record'].create({
                    'plan_id': plan.id,
                    'rule_id': calc_res.get('applied_rule_id'),
                    'salesperson_id': lead.user_id.id,
                    'team_id': lead.team_id.id if lead.team_id else False,
                    'company_id': lead.company_id.id,
                    'source_type': 'crm_lead',
                    'deal_id': lead.id,
                    'date': fields.Date.context_today(lead),
                    'amount': base_amount,
                    'commission_rate': calc_res.get('commission_rate', 0.0),
                    'commission_value': calc_res.get('commission_value', 0.0),
                    'state': 'draft',
                    'note': _('Tự động ghi nhận khi Deal chốt thành công (Won).'),
                })
                lead.message_post(body=_(
                    'Đã tự động tạo bản ghi hoa hồng <b>%s</b> cho nhân viên <b>%s</b>: %s (%s%%).'
                ) % (
                    record.name,
                    lead.user_id.name,
                    record.commission_value,
                    record.commission_rate,
                ))

    def action_generate_commission_manual(self):
        """Nút bấm thủ công trên Form CRM để tính hoa hồng nếu chưa có."""
        self.ensure_one()
        existing = self.env['commission.record'].search([
            ('source_type', '=', 'crm_lead'),
            ('deal_id', '=', self.id),
            ('salesperson_id', '=', self.user_id.id),
            ('state', '!=', 'cancel'),
        ], limit=1)
        if existing:
            raise UserError(_('Cơ hội này đã có bản ghi hoa hồng hợp lệ (%s).') % existing.name)

        self._auto_create_deal_commission()
        if not self.commission_record_ids:
            raise UserError(_('Không thể sinh hoa hồng. Vui lòng kiểm tra lại Doanh thu dự kiến hoặc Chính sách hoa hồng áp dụng.'))

    def action_view_commissions(self):
        self.ensure_one()
        return {
            'name': _('Hoa hồng cơ hội: %s') % self.name,
            'type': 'ir.actions.act_window',
            'res_model': 'commission.record',
            'view_mode': 'list,form',
            'domain': [('deal_id', '=', self.id)],
            'context': {
                'default_deal_id': self.id,
                'default_source_type': 'crm_lead',
                'default_salesperson_id': self.user_id.id if self.user_id else False,
                'default_team_id': self.team_id.id if self.team_id else False,
                'default_amount': self.expected_revenue,
            },
        }

