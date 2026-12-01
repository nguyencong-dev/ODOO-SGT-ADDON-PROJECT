# -*- coding: utf-8 -*-
from odoo import api, fields, models, _
from odoo.exceptions import ValidationError


class CommissionPlan(models.Model):
    _name = 'commission.plan'
    _description = 'Chính sách hoa hồng Sales'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'sequence, id desc'

    name = fields.Char(string='Tên chính sách', required=True, tracking=True)
    code = fields.Char(string='Mã chính sách', copy=False)
    sequence = fields.Integer(string='Thứ tự ưu tiên', default=10)
    active = fields.Boolean(string='Đang hoạt động', default=True, tracking=True)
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

    trigger_event = fields.Selection([
        ('deal_won', 'Khi chốt Deal Won (CRM Lead)'),
        ('invoice_paid', 'Khi Hóa đơn đã thanh toán (Account Move Paid)'),
        ('both', 'Cả hai (Deal Won & Invoice Paid)'),
    ], string='Sự kiện kích hoạt', default='deal_won', required=True, tracking=True,
       help='Xác định thời điểm hệ thống tự động sinh bản ghi hoa hồng.')

    apply_to = fields.Selection([
        ('all', 'Áp dụng chung toàn bộ'),
        ('team', 'Áp dụng theo Đội ngũ Sales'),
        ('user', 'Áp dụng theo Nhân viên Sales cụ thể'),
    ], string='Đối tượng áp dụng', default='all', required=True, tracking=True)

    team_ids = fields.Many2many(
        'crm.team',
        'commission_plan_crm_team_rel',
        'plan_id',
        'team_id',
        string='Đội ngũ Sales áp dụng',
    )
    user_ids = fields.Many2many(
        'res.users',
        'commission_plan_res_users_rel',
        'plan_id',
        'user_id',
        string='Nhân viên Sales áp dụng',
    )

    rule_ids = fields.One2many(
        'commission.rule',
        'plan_id',
        string='Chi tiết quy tắc tính',
        copy=True,
    )

    record_count = fields.Integer(
        string='Số bản ghi hoa hồng',
        compute='_compute_record_count',
    )
    note = fields.Html(string='Ghi chú / Quy chế hoa hồng')

    def _compute_record_count(self):
        record_data = self.env['commission.record']._read_group(
            [('plan_id', 'in', self.ids)],
            ['plan_id'],
            ['__count'],
        )
        mapped_count = {plan.id: count for plan, count in record_data}
        for plan in self:
            plan.record_count = mapped_count.get(plan.id, 0)

    def action_view_records(self):
        self.ensure_one()
        return {
            'name': _('Bản ghi hoa hồng: %s') % self.name,
            'type': 'ir.actions.act_window',
            'res_model': 'commission.record',
            'view_mode': 'list,kanban,form,pivot,graph',
            'domain': [('plan_id', '=', self.id)],
            'context': {'default_plan_id': self.id},
        }

    def calculate_commission(self, salesperson, base_amount, product=None):
        """
        Tính toán hoa hồng dựa trên quy tắc trong chính sách.
        Trả về dict: {
            'commission_rate': float,
            'commission_value': float,
            'applied_rule_id': int,
        }
        """
        self.ensure_one()
        if base_amount <= 0:
            return {'commission_rate': 0.0, 'commission_value': 0.0, 'applied_rule_id': False}

        # Sắp xếp rules theo sequence
        rules = self.rule_ids.sorted(key=lambda r: (r.sequence, r.id))

        # 1. Tìm rule theo sản phẩm / nhóm sản phẩm trước (độ ưu tiên cao hơn)
        matching_rule = False
        if product:
            for rule in rules:
                if rule.rule_type == 'product':
                    if rule.product_id and rule.product_id == product:
                        matching_rule = rule
                        break
                    elif rule.category_id and product.categ_id and product.categ_id.id == rule.category_id.id:
                        matching_rule = rule
                        break

        # 2. Nếu chưa tìm được rule sản phẩm, tìm rule theo tier hoặc fixed
        if not matching_rule:
            for rule in rules:
                if rule.rule_type in ('tier', 'fixed'):
                    matching_rule = rule
                    break

        if not matching_rule:
            return {'commission_rate': 0.0, 'commission_value': 0.0, 'applied_rule_id': False}

        # 3. Tính toán theo loại rule
        commission_rate = 0.0
        commission_value = 0.0

        if matching_rule.rule_type == 'fixed':
            if matching_rule.rate_type == 'percentage':
                commission_rate = matching_rule.rate
                commission_value = base_amount * (commission_rate / 100.0)
            else:
                commission_rate = 0.0
                commission_value = matching_rule.fixed_amount

        elif matching_rule.rule_type == 'product':
            if matching_rule.rate_type == 'percentage':
                commission_rate = matching_rule.rate
                commission_value = base_amount * (commission_rate / 100.0)
            else:
                commission_rate = 0.0
                commission_value = matching_rule.fixed_amount

        elif matching_rule.rule_type == 'tier':
            tiers = matching_rule.tier_ids.sorted(key=lambda t: t.amount_from)
            if matching_rule.tier_calculation == 'flat':
                # Bậc thang toàn phần: lấy tier phù hợp với base_amount
                matched_tier = False
                for tier in tiers:
                    if tier.amount_from <= base_amount and (tier.amount_to == 0 or base_amount <= tier.amount_to):
                        matched_tier = tier
                        break
                if matched_tier:
                    commission_rate = matched_tier.rate
                    commission_value = (base_amount * (matched_tier.rate / 100.0)) + matched_tier.fixed_amount
            else:
                # Lũy tiến từng phần
                remaining_amount = base_amount
                total_val = 0.0
                for tier in tiers:
                    tier_max = tier.amount_to if tier.amount_to > 0 else float('inf')
                    tier_span = tier_max - tier.amount_from
                    if remaining_amount > 0 and base_amount >= tier.amount_from:
                        taxable_in_tier = min(remaining_amount, tier_span)
                        total_val += (taxable_in_tier * (tier.rate / 100.0)) + tier.fixed_amount
                        remaining_amount -= taxable_in_tier
                commission_value = total_val
                commission_rate = (commission_value / base_amount * 100.0) if base_amount else 0.0

        return {
            'commission_rate': round(commission_rate, 2),
            'commission_value': round(commission_value, 2),
            'applied_rule_id': matching_rule.id,
        }

