# -*- coding: utf-8 -*-
from odoo import api, fields, models, _
from odoo.exceptions import UserError


class AccountMove(models.Model):
    _inherit = 'account.move'

    commission_plan_id = fields.Many2one(
        'commission.plan',
        string='Chính sách hoa hồng',
        compute='_compute_commission_plan_id',
        store=True,
        readonly=False,
        help='Chính sách hoa hồng áp dụng cho hóa đơn này.',
    )
    commission_record_ids = fields.One2many(
        'commission.record',
        'invoice_id',
        string='Bản ghi hoa hồng',
    )
    commission_count = fields.Integer(
        string='Số lượng hoa hồng',
        compute='_compute_commission_info',
    )
    commission_total = fields.Monetary(
        string='Tổng hoa hồng',
        compute='_compute_commission_info',
        currency_field='currency_id',
    )

    @api.depends('invoice_user_id', 'team_id', 'company_id')
    def _compute_commission_plan_id(self):
        for move in self:
            if not move.commission_plan_id:
                move.commission_plan_id = move._get_applicable_commission_plan()

    @api.depends('commission_record_ids.commission_value', 'commission_record_ids.state')
    def _compute_commission_info(self):
        for move in self:
            records = move.commission_record_ids.filtered(lambda r: r.state != 'cancel')
            move.commission_count = len(records)
            move.commission_total = sum(records.mapped('commission_value'))

    def _get_applicable_commission_plan(self):
        """Tìm chính sách hoa hồng phù hợp cho Hóa đơn."""
        self.ensure_one()
        Plan = self.env['commission.plan']

        user = self.invoice_user_id
        if user and hasattr(user, 'commission_plan_id') and user.commission_plan_id:
            return user.commission_plan_id

        if self.team_id and hasattr(self.team_id, 'commission_plan_id') and self.team_id.commission_plan_id:
            return self.team_id.commission_plan_id

        if user:
            user_plan = Plan.search([
                ('active', '=', True),
                ('company_id', '=', self.company_id.id),
                ('trigger_event', 'in', ('invoice_paid', 'both')),
                ('apply_to', '=', 'user'),
                ('user_ids', 'in', [user.id]),
            ], limit=1)
            if user_plan:
                return user_plan

        if self.team_id:
            team_plan = Plan.search([
                ('active', '=', True),
                ('company_id', '=', self.company_id.id),
                ('trigger_event', 'in', ('invoice_paid', 'both')),
                ('apply_to', '=', 'team'),
                ('team_ids', 'in', [self.team_id.id]),
            ], limit=1)
            if team_plan:
                return team_plan

        general_plan = Plan.search([
            ('active', '=', True),
            ('company_id', '=', self.company_id.id),
            ('trigger_event', 'in', ('invoice_paid', 'both')),
            ('apply_to', '=', 'all'),
        ], limit=1)
        return general_plan or False

    def write(self, vals):
        prev_states = {move.id: move.payment_state for move in self}
        res = super().write(vals)

        # Kiểm tra nếu payment_state chuyển sang in_payment hoặc paid
        if not self.env.context.get('skip_auto_commission'):
            for move in self:
                old_pay_state = prev_states.get(move.id)
                new_pay_state = move.payment_state
                if old_pay_state not in ('paid', 'in_payment') and new_pay_state in ('paid', 'in_payment'):
                    move._auto_create_invoice_commission()
        return res

    def _auto_create_invoice_commission(self):
        """Tự động tính hoa hồng khi hóa đơn chuyển sang trạng thái đã thanh toán."""
        for move in self:
            if move.move_type not in ('out_invoice', 'out_refund'):
                continue

            salesperson = move.invoice_user_id
            if not salesperson:
                continue

            # Kiểm tra chống tính trùng (Anti-duplication)
            existing = self.env['commission.record'].search([
                ('source_type', '=', 'account_move'),
                ('invoice_id', '=', move.id),
                ('salesperson_id', '=', salesperson.id),
                ('state', '!=', 'cancel'),
            ], limit=1)
            if existing:
                continue

            plan = move.commission_plan_id or move._get_applicable_commission_plan()
            if not plan or plan.trigger_event not in ('invoice_paid', 'both'):
                continue

            # Xác định xem plan có quy tắc theo sản phẩm không
            has_product_rules = any(r.rule_type == 'product' for r in plan.rule_ids)

            is_refund = (move.move_type == 'out_refund')
            multiplier = -1.0 if is_refund else 1.0

            if has_product_rules:
                # Tính chi tiết theo từng dòng sản phẩm
                lines = move.invoice_line_ids.filtered(lambda l: not l.display_type and l.price_subtotal != 0)
                for line in lines:
                    line_base = abs(line.price_subtotal)
                    calc_res = plan.calculate_commission(salesperson, line_base, product=line.product_id)
                    val = calc_res.get('commission_value', 0.0) * multiplier
                    rate = calc_res.get('commission_rate', 0.0)
                    if val != 0:
                        self.env['commission.record'].create({
                            'plan_id': plan.id,
                            'rule_id': calc_res.get('applied_rule_id'),
                            'salesperson_id': salesperson.id,
                            'team_id': move.team_id.id if move.team_id else False,
                            'company_id': move.company_id.id,
                            'source_type': 'account_move',
                            'invoice_id': move.id,
                            'product_id': line.product_id.id if line.product_id else False,
                            'date': fields.Date.context_today(move),
                            'amount': line.price_subtotal,
                            'commission_rate': rate,
                            'commission_value': val,
                            'state': 'draft',
                            'note': _('Tính hoa hồng theo sản phẩm %s trên hóa đơn %s') % (
                                line.product_id.display_name if line.product_id else '', move.name
                            ),
                        })
            else:
                # Tính trên tổng doanh thu chưa thuế của hóa đơn
                base_amount = abs(move.amount_untaxed)
                if base_amount <= 0:
                    continue
                calc_res = plan.calculate_commission(salesperson, base_amount)
                val = calc_res.get('commission_value', 0.0) * multiplier
                rate = calc_res.get('commission_rate', 0.0)
                if val != 0:
                    self.env['commission.record'].create({
                        'plan_id': plan.id,
                        'rule_id': calc_res.get('applied_rule_id'),
                        'salesperson_id': salesperson.id,
                        'team_id': move.team_id.id if move.team_id else False,
                        'company_id': move.company_id.id,
                        'source_type': 'account_move',
                        'invoice_id': move.id,
                        'date': fields.Date.context_today(move),
                        'amount': move.amount_untaxed,
                        'commission_rate': rate,
                        'commission_value': val,
                        'state': 'draft',
                        'note': _('Tính hoa hồng khi hóa đơn %s được thanh toán.') % move.name,
                    })

    def action_generate_commission_manual(self):
        self.ensure_one()
        existing = self.env['commission.record'].search([
            ('source_type', '=', 'account_move'),
            ('invoice_id', '=', self.id),
            ('salesperson_id', '=', self.invoice_user_id.id),
            ('state', '!=', 'cancel'),
        ], limit=1)
        if existing:
            raise UserError(_('Hóa đơn này đã có bản ghi hoa hồng hợp lệ (%s).') % existing.name)
        self._auto_create_invoice_commission()
        if not self.commission_record_ids:
            raise UserError(_('Không thể sinh hoa hồng. Vui lòng kiểm tra trạng thái thanh toán hoặc chính sách hoa hồng áp dụng.'))

    def action_view_commissions(self):
        self.ensure_one()
        return {
            'name': _('Hoa hồng hóa đơn: %s') % self.name,
            'type': 'ir.actions.act_window',
            'res_model': 'commission.record',
            'view_mode': 'list,form',
            'domain': [('invoice_id', '=', self.id)],
            'context': {
                'default_invoice_id': self.id,
                'default_source_type': 'account_move',
                'default_salesperson_id': self.invoice_user_id.id if self.invoice_user_id else False,
                'default_team_id': self.team_id.id if self.team_id else False,
                'default_amount': self.amount_untaxed,
            },
        }

