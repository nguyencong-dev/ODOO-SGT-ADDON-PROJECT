# -*- coding: utf-8 -*-
from odoo import api, fields, models, _
from odoo.exceptions import UserError, ValidationError


class CommissionSettlement(models.Model):
    _name = 'commission.settlement'
    _description = 'Đợt tổng hợp chi trả hoa hồng'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'date_end desc, id desc'

    name = fields.Char(
        string='Mã đợt chi trả',
        default=lambda self: _('Mới'),
        copy=False,
        readonly=True,
        tracking=True,
    )
    date_start = fields.Date(
        string='Từ ngày',
        required=True,
        default=lambda self: fields.Date.today().replace(day=1),
    )
    date_end = fields.Date(
        string='Đến ngày',
        required=True,
        default=fields.Date.context_today,
    )
    salesperson_id = fields.Many2one(
        'res.users',
        string='Nhân viên Sales (Để trống = Toàn bộ)',
        tracking=True,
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

    record_ids = fields.One2many(
        'commission.record',
        'settlement_id',
        string='Danh sách hoa hồng chi trả',
    )
    record_count = fields.Integer(
        string='Số lượng bản ghi',
        compute='_compute_totals',
        store=True,
    )
    total_base_amount = fields.Monetary(
        string='Tổng doanh thu',
        compute='_compute_totals',
        store=True,
    )
    total_commission = fields.Monetary(
        string='Tổng tiền hoa hồng',
        compute='_compute_totals',
        store=True,
    )

    state = fields.Selection([
        ('draft', 'Dự thảo'),
        ('confirmed', 'Đã xác nhận'),
        ('paid', 'Đã hoàn tất chi trả'),
        ('cancel', 'Đã hủy'),
    ], string='Trạng thái', default='draft', required=True, tracking=True)

    note = fields.Text(string='Ghi chú')

    @api.depends('record_ids.amount', 'record_ids.commission_value')
    def _compute_totals(self):
        for rec in self:
            rec.record_count = len(rec.record_ids)
            rec.total_base_amount = sum(rec.record_ids.mapped('amount'))
            rec.total_commission = sum(rec.record_ids.mapped('commission_value'))

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if not vals.get('name') or vals.get('name') == _('Mới'):
                vals['name'] = self.env['ir.sequence'].next_by_code('commission.settlement') or _('Mới')
        return super().create(vals_list)

    def action_fetch_approved_records(self):
        """Lấy tất cả các bản ghi hoa hồng đã duyệt trong khoảng thời gian để đưa vào đợt thanh toán."""
        self.ensure_one()
        if self.state != 'draft':
            raise UserError(_('Chỉ có thể lấy bản ghi hoa hồng khi đợt chi trả ở trạng thái Dự thảo.'))

        domain = [
            ('state', '=', 'approved'),
            ('settlement_id', '=', False),
            ('company_id', '=', self.company_id.id),
            ('date', '>=', self.date_start),
            ('date', '<=', self.date_end),
        ]
        if self.salesperson_id:
            domain.append(('salesperson_id', '=', self.salesperson_id.id))

        records = self.env['commission.record'].search(domain)
        if not records:
            raise UserError(_('Không tìm thấy bản ghi hoa hồng nào ở trạng thái "Đã duyệt" trong khoảng thời gian đã chọn.'))

        records.write({'settlement_id': self.id})
        self.message_post(body=_('Đã nạp thành công %s bản ghi hoa hồng vào đợt chi trả.') % len(records))

    def action_confirm(self):
        for rec in self:
            if not rec.record_ids:
                raise UserError(_('Đợt chi trả chưa có bản ghi hoa hồng nào.'))
            rec.state = 'confirmed'
            rec.message_post(body=_('Đợt chi trả hoa hồng đã được xác nhận.'))

    def action_pay(self):
        today = fields.Date.context_today(self)
        for rec in self:
            if rec.state != 'confirmed':
                raise UserError(_('Đợt chi trả phải được xác nhận trước khi hoàn tất thanh toán.'))
            rec.record_ids.write({
                'state': 'paid',
                'payment_date': today,
            })
            rec.state = 'paid'
            rec.message_post(body=_('Đã hoàn tất chi trả %s bản ghi hoa hồng (Tổng tiền: %s).') % (
                len(rec.record_ids), rec.total_commission
            ))

    def action_cancel(self):
        for rec in self:
            if rec.state == 'paid':
                raise UserError(_('Không thể hủy đợt chi trả đã hoàn tất.'))
            # Gỡ bỏ liên kết settlement_id để các record có thể đưa vào đợt khác
            rec.record_ids.write({'settlement_id': False})
            rec.state = 'cancel'
            rec.message_post(body=_('Đợt chi trả đã bị hủy.'))

    def action_draft(self):
        for rec in self:
            if rec.state == 'paid':
                raise UserError(_('Không thể đưa đợt chi trả đã hoàn tất về dự thảo.'))
            rec.state = 'draft'
