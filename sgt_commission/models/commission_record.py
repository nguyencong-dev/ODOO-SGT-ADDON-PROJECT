# -*- coding: utf-8 -*-
from odoo import api, fields, models, _
from odoo.exceptions import ValidationError, UserError


class CommissionRecord(models.Model):
    _name = 'commission.record'
    _description = 'Bản ghi hoa hồng Sales'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'date desc, id desc'

    name = fields.Char(
        string='Mã hoa hồng',
        default=lambda self: _('Mới'),
        copy=False,
        readonly=True,
        tracking=True,
    )
    plan_id = fields.Many2one(
        'commission.plan',
        string='Chính sách áp dụng',
        ondelete='set null',
        index=True,
    )
    rule_id = fields.Many2one(
        'commission.rule',
        string='Quy tắc chi tiết',
        ondelete='set null',
    )
    salesperson_id = fields.Many2one(
        'res.users',
        string='Nhân viên kinh doanh',
        required=True,
        tracking=True,
        index=True,
    )
    team_id = fields.Many2one(
        'crm.team',
        string='Đội ngũ Sales',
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

    source_type = fields.Selection([
        ('crm_lead', 'Cơ hội (CRM Deal Won)'),
        ('account_move', 'Hóa đơn đã thanh toán (Invoice Paid)'),
        ('manual', 'Tạo thủ công / Điều chỉnh'),
    ], string='Nguồn phát sinh', required=True, default='manual', tracking=True)

    deal_id = fields.Many2one(
        'crm.lead',
        string='Cơ hội / Deal (CRM)',
        ondelete='set null',
        index=True,
    )
    order_id = fields.Many2one(
        'sale.order',
        string='Đơn bán hàng',
        ondelete='set null',
        index=True,
    )
    invoice_id = fields.Many2one(
        'account.move',
        string='Hóa đơn thanh toán',
        ondelete='set null',
        index=True,
    )
    product_id = fields.Many2one(
        'product.product',
        string='Sản phẩm tính hoa hồng',
        ondelete='set null',
    )

    date = fields.Date(
        string='Ngày ghi nhận',
        default=fields.Date.context_today,
        required=True,
        tracking=True,
    )
    amount = fields.Monetary(
        string='Doanh số tính hoa hồng',
        required=True,
        tracking=True,
    )
    commission_rate = fields.Float(
        string='Tỷ lệ (%)',
        digits=(5, 2),
    )
    commission_value = fields.Monetary(
        string='Tiền hoa hồng',
        required=True,
        tracking=True,
    )

    state = fields.Selection([
        ('draft', 'Dự thảo'),
        ('approved', 'Đã duyệt'),
        ('paid', 'Đã chi trả'),
        ('cancel', 'Đã hủy'),
    ], string='Trạng thái', default='draft', required=True, tracking=True, index=True)

    settlement_id = fields.Many2one(
        'commission.settlement',
        string='Đợt chi trả',
        ondelete='set null',
        index=True,
    )
    payment_date = fields.Date(
        string='Ngày chi trả',
        tracking=True,
    )
    note = fields.Text(string='Ghi chú')

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if not vals.get('name') or vals.get('name') == _('Mới'):
                vals['name'] = self.env['ir.sequence'].next_by_code('commission.record') or _('Mới')
            # Tự động điền team_id nếu chưa có
            if not vals.get('team_id') and vals.get('salesperson_id'):
                user = self.env['res.users'].browse(vals['salesperson_id'])
                if user.sale_team_id:
                    vals['team_id'] = user.sale_team_id.id
        records = super().create(vals_list)
        for rec in records:
            rec._check_anti_duplication()
        return records

    def write(self, vals):
        res = super().write(vals)
        if any(f in vals for f in ('deal_id', 'invoice_id', 'salesperson_id', 'state', 'product_id')):
            for rec in self:
                rec._check_anti_duplication()
        return res

    def _check_anti_duplication(self):
        """
        Cơ chế chống tính trùng (Anti-duplication):
        Không cho phép tồn tại 2 bản ghi hoa hồng chưa hủy (state != 'cancel')
        cho cùng 1 Deal Won hoặc cùng 1 Hóa đơn / Dòng sản phẩm của cùng 1 Salesperson.
        """
        self.ensure_one()
        if self.state == 'cancel':
            return

        # 1. Kiểm tra theo Deal Won
        if self.source_type == 'crm_lead' and self.deal_id and self.salesperson_id:
            duplicate = self.search([
                ('id', '!=', self.id),
                ('source_type', '=', 'crm_lead'),
                ('deal_id', '=', self.deal_id.id),
                ('salesperson_id', '=', self.salesperson_id.id),
                ('state', '!=', 'cancel'),
            ], limit=1)
            if duplicate:
                raise ValidationError(_(
                    'Trùng lặp hoa hồng: Deal "%s" đã được ghi nhận hoa hồng cho nhân viên %s trong bản ghi %s!'
                ) % (self.deal_id.name, self.salesperson_id.name, duplicate.name))

        # 2. Kiểm tra theo Hóa đơn (Invoice)
        if self.source_type == 'account_move' and self.invoice_id and self.salesperson_id:
            domain = [
                ('id', '!=', self.id),
                ('source_type', '=', 'account_move'),
                ('invoice_id', '=', self.invoice_id.id),
                ('salesperson_id', '=', self.salesperson_id.id),
                ('state', '!=', 'cancel'),
            ]
            if self.product_id:
                domain.append(('product_id', '=', self.product_id.id))
            duplicate = self.search(domain, limit=1)
            if duplicate:
                raise ValidationError(_(
                    'Trùng lặp hoa hồng: Hóa đơn "%s" đã được tính hoa hồng cho nhân viên %s trong bản ghi %s!'
                ) % (self.invoice_id.name, self.salesperson_id.name, duplicate.name))

    def action_approve(self):
        for rec in self:
            if rec.state != 'draft':
                raise UserError(_('Chỉ bản ghi ở trạng thái Dự thảo mới có thể phê duyệt.'))
            rec.state = 'approved'
            rec.message_post(body=_('Bản ghi hoa hồng đã được phê duyệt.'))

    def action_paid(self):
        today = fields.Date.context_today(self)
        for rec in self:
            if rec.state not in ('approved', 'draft'):
                raise UserError(_('Chỉ có thể chi trả cho bản ghi đã duyệt hoặc dự thảo.'))
            rec.write({
                'state': 'paid',
                'payment_date': today,
            })
            rec.message_post(body=_('Bản ghi hoa hồng đã được chi trả vào ngày %s.') % today)

    def action_draft(self):
        for rec in self:
            if rec.state == 'paid' and rec.settlement_id and rec.settlement_id.state == 'paid':
                raise UserError(_('Không thể đưa về dự thảo vì bản ghi đã thuộc Đợt chi trả đã hoàn tất.'))
            rec.write({
                'state': 'draft',
                'payment_date': False,
            })
            rec.message_post(body=_('Bản ghi hoa hồng đã được chuyển về Dự thảo.'))

    def action_cancel(self):
        for rec in self:
            if rec.state == 'paid':
                raise UserError(_('Không thể hủy bản ghi hoa hồng đã chi trả thực tế.'))
            rec.write({'state': 'cancel'})
            rec.message_post(body=_('Bản ghi hoa hồng đã bị hủy.'))

