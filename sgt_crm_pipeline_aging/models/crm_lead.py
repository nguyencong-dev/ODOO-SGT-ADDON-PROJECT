# -*- coding: utf-8 -*-
from odoo import models, fields, api, _
import logging

_logger = logging.getLogger(__name__)

class CrmLead(models.Model):
    _inherit = 'crm.lead'

    entered_stage_date = fields.Datetime(
        string="Ngày vào Stage",
        default=fields.Datetime.now,
        copy=False,
        tracking=True,
        index=True,
        help="Thời điểm Deal bắt đầu vào giai đoạn (Stage) hiện tại."
    )
    age_days = fields.Integer(
        string="Aging (Ngày)",
        compute="_compute_age_days",
        store=True,
        readonly=True,
        index=True,
        help="Số ngày Deal đã nằm ở giai đoạn hiện tại."
    )
    is_stage_exceeded = fields.Boolean(
        string="Quá hạn Stage",
        compute="_compute_age_days",
        store=True,
        readonly=True,
        index=True,
        help="Đánh dấu True nếu số ngày ở stage vượt quá ngưỡng cho phép của Stage."
    )
    aging_status = fields.Selection(
        [
            ('normal', 'Bình thường'),
            ('warning', 'Sắp trễ'),
            ('danger', 'Quá hạn'),
        ],
        string="Trạng thái Aging",
        compute="_compute_age_days",
        store=True,
        readonly=True,
        default='normal',
        help="Trạng thái cảnh báo: Bình thường (< 75% ngưỡng), Sắp trễ (>= 75% ngưỡng), Quá hạn (> ngưỡng)."
    )
    stage_max_days = fields.Integer(
        related="stage_id.max_days_allowed",
        string="Ngưỡng Stage (Ngày)",
        readonly=True
    )

    @api.depends('entered_stage_date', 'stage_id', 'stage_id.max_days_allowed', 'stage_id.is_won', 'won_status', 'active', 'probability')
    def _compute_age_days(self):
        today = fields.Date.context_today(self)
        for lead in self:
            # 1. Tính số ngày đã ở trong stage hiện tại
            ref_dt = lead.entered_stage_date or lead.date_last_stage_update or lead.create_date
            if ref_dt:
                ref_date = fields.Datetime.to_datetime(ref_dt).date()
                lead.age_days = max(0, (today - ref_date).days)
            else:
                lead.age_days = 0

            # 2. Bỏ qua cảnh báo nếu Deal đã kết thúc (Won/Lost/Inactive)
            is_closed = (
                not lead.active or
                lead.won_status in ('won', 'lost') or
                lead.probability == 100 or
                (lead.stage_id and lead.stage_id.is_won)
            )
            if is_closed:
                lead.is_stage_exceeded = False
                lead.aging_status = 'normal'
                continue

            # 3. So sánh với ngưỡng ngày của Stage
            threshold = 0
            if lead.stage_id:
                threshold = lead.stage_id.max_days_allowed or getattr(lead.stage_id, 'rotting_threshold_days', 0) or 0

            if threshold > 0:
                if lead.age_days > threshold:
                    lead.is_stage_exceeded = True
                    lead.aging_status = 'danger'
                elif lead.age_days >= int(threshold * 0.75):
                    lead.is_stage_exceeded = False
                    lead.aging_status = 'warning'
                else:
                    lead.is_stage_exceeded = False
                    lead.aging_status = 'normal'
            else:
                lead.is_stage_exceeded = False
                lead.aging_status = 'normal'

    @api.model_create_multi
    def create(self, vals_list):
        now = fields.Datetime.now()
        for vals in vals_list:
            if not vals.get('entered_stage_date'):
                vals['entered_stage_date'] = now
        return super().create(vals_list)

    def write(self, vals):
        if 'stage_id' in vals:
            vals['entered_stage_date'] = fields.Datetime.now()
        return super().write(vals)

    @api.model
    def _cron_update_pipeline_aging(self):
        """Cron job chạy định kỳ hàng đêm để tính toán lại số ngày lưu stage cho các deal đang mở."""
        _logger.info("Bắt đầu chạy Cron _cron_update_pipeline_aging")
        open_leads = self.search([
            ('active', '=', True),
            ('type', '=', 'opportunity'),
            ('stage_id.is_won', '=', False),
        ])
        if open_leads:
            open_leads._compute_age_days()
        _logger.info("Hoàn tất cập nhật Aging cho %s cơ hội.", len(open_leads))

    @api.model
    def _cron_notify_stale_deals(self):
        """Cron job chạy định kỳ để gửi activity và email cảnh báo các deal bị kẹt cho Salesperson và Manager."""
        _logger.info("Bắt đầu chạy Cron _cron_notify_stale_deals")
        stale_leads = self.search([
            ('active', '=', True),
            ('type', '=', 'opportunity'),
            ('is_stage_exceeded', '=', True),
        ])

        if not stale_leads:
            _logger.info("Không có Deal nào bị quá hạn stage.")
            return

        # 1. Tạo Activity cho Salesperson (hoặc Team Leader)
        activity_type = self.env.ref('mail.mail_activity_data_todo', raise_if_not_found=False)
        today = fields.Date.context_today(self)

        for lead in stale_leads:
            responsible_user = lead.user_id or (lead.team_id and lead.team_id.user_id) or self.env.user
            # Tránh tạo trùng lặp nếu đã có activity cùng loại chưa hoàn tất
            existing_act = self.env['mail.activity'].search([
                ('res_model', '=', 'crm.lead'),
                ('res_id', '=', lead.id),
                ('summary', 'like', 'Deal quá hạn'),
                ('user_id', '=', responsible_user.id),
            ], limit=1)

            if not existing_act and activity_type:
                stage_name = lead.stage_id.name or 'Giai đoạn'
                threshold = lead.stage_id.max_days_allowed or getattr(lead.stage_id, 'rotting_threshold_days', 0)
                currency = lead.company_currency.symbol or 'VNĐ'
                self.env['mail.activity'].create({
                    'res_model_id': self.env['ir.model']._get_id('crm.lead'),
                    'res_id': lead.id,
                    'activity_type_id': activity_type.id,
                    'summary': f"Deal quá hạn tại {stage_name} ({lead.age_days} ngày)",
                    'note': (
                        f"<p>⚠️ <b>CẢNH BÁO DEAL BỊ NGHẼN STAGE:</b><br/>"
                        f"Cơ hội: <b>{lead.name}</b><br/>"
                        f"Giai đoạn hiện tại: <b>{stage_name}</b><br/>"
                        f"Thời gian lưu: <b>{lead.age_days} ngày</b> (Ngưỡng cho phép: {threshold} ngày)<br/>"
                        f"Doanh thu dự kiến: <b>{lead.expected_revenue:,.0f} {currency}</b><br/>"
                        f"<i>Vui lòng chủ động kiểm tra và cập nhật tiến độ cơ hội này!</i></p>"
                    ),
                    'user_id': responsible_user.id,
                    'date_deadline': today,
                })

        # 2. Gửi Email thông báo tổng hợp tới Sales Manager (nếu được bật trong Settings)
        ICPSudo = self.env['ir.config_parameter'].sudo()
        enable_email = ICPSudo.get_param('sgt_crm_pipeline_aging.enable_email', 'True') == 'True'
        smtp_user = ICPSudo.get_param('sgt_crm_pipeline_aging.smtp_user', '')
        fallback_email = ICPSudo.get_param('sgt_crm_pipeline_aging.alert_recipient_email', '')

        if not enable_email:
            _logger.info("Tính năng gửi email cảnh báo tự động đang bị tắt trong Settings.")
            return

        template = self.env.ref('sgt_crm_pipeline_aging.email_template_stale_deals_manager', raise_if_not_found=False)
        mail_server = self.env['ir.mail_server'].sudo().search([('name', '=', 'Pipeline Aging SMTP')], limit=1)
        mail_server_id = mail_server.id if mail_server else False
        email_from = smtp_user or (self.env.company.email or 'admin@example.com')

        if template:
            # Nhóm các deal quá hạn theo Team
            teams = stale_leads.mapped('team_id')
            for team in teams:
                manager = team.user_id
                target_email = manager.email if (manager and manager.email) else fallback_email
                if target_email:
                    team_leads = stale_leads.filtered(lambda l: l.team_id == team)
                    try:
                        email_values = {
                            'email_to': target_email,
                            'email_from': email_from,
                            'mail_server_id': mail_server_id,
                        }
                        template.with_context(
                            manager_name=manager.name if manager else 'Sales Manager',
                            team_name=team.name,
                            team_leads=team_leads,
                            stale_count=len(team_leads),
                            total_revenue=sum(team_leads.mapped('expected_revenue')),
                        ).send_mail(team.id, force_send=True, email_values=email_values)
                        _logger.info("Đã gửi email cảnh báo cho team %s tới %s", team.name, target_email)
                    except Exception as e:
                        _logger.error("Lỗi khi gửi email cảnh báo deal quá hạn cho %s: %s", target_email, e)

        _logger.info("Hoàn tất xử lý thông báo cho %s deal quá hạn.", len(stale_leads))

