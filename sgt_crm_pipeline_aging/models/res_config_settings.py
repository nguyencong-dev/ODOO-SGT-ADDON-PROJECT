# -*- coding: utf-8 -*-
from odoo import models, fields, api, exceptions, _

class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    aging_smtp_host = fields.Char(
        string="SMTP Server",
        default="smtp.gmail.com",
        config_parameter="sgt_crm_pipeline_aging.smtp_host",
        help="Địa chỉ máy chủ SMTP (ví dụ: smtp.gmail.com, smtp.office365.com, smtp.sendgrid.net)"
    )
    aging_smtp_port = fields.Integer(
        string="SMTP Port",
        default=465,
        config_parameter="sgt_crm_pipeline_aging.smtp_port",
        help="Cổng kết nối SMTP (thường là 465 cho SSL hoặc 587 cho TLS/STARTTLS)"
    )
    aging_smtp_encryption = fields.Selection(
        [
            ('none', 'Không bảo mật (None)'),
            ('starttls', 'TLS (STARTTLS)'),
            ('ssl', 'SSL/TLS'),
        ],
        string="Mã hóa kết nối",
        default='ssl',
        config_parameter="sgt_crm_pipeline_aging.smtp_encryption",
        help="Phương thức mã hóa kết nối"
    )
    aging_smtp_user = fields.Char(
        string="Tài khoản / Email gửi",
        config_parameter="sgt_crm_pipeline_aging.smtp_user",
        help="Địa chỉ email hoặc tài khoản đăng nhập máy chủ SMTP (ví dụ: your_email@gmail.com)"
    )
    aging_smtp_pass = fields.Char(
        string="Mật khẩu / App Password",
        config_parameter="sgt_crm_pipeline_aging.smtp_pass",
        help="Mật khẩu hoặc Google App Password (mật khẩu ứng dụng 16 ký tự)"
    )
    aging_alert_recipient_email = fields.Char(
        string="Email nhận cảnh báo thử nghiệm (Admin / Fallback)",
        config_parameter="sgt_crm_pipeline_aging.alert_recipient_email",
        help="Email thật của bạn để nhận mail test hoặc làm email dự phòng nhận cảnh báo"
    )
    aging_alert_enable_email = fields.Boolean(
        string="Bật tự động gửi Email cảnh báo",
        default=True,
        config_parameter="sgt_crm_pipeline_aging.enable_email",
        help="Bật/Tắt tính năng gửi email tự động khi chạy Cron job cảnh báo hàng ngày"
    )

    def set_values(self):
        super().set_values()
        # Tự động đồng bộ cấu hình vào máy chủ thư đi ir.mail_server
        if self.aging_smtp_host and self.aging_smtp_user:
            MailServer = self.env['ir.mail_server'].sudo()
            server = MailServer.search([('name', '=', 'Pipeline Aging SMTP')], limit=1)
            server_vals = {
                'name': 'Pipeline Aging SMTP',
                'smtp_host': self.aging_smtp_host,
                'smtp_port': self.aging_smtp_port or 465,
                'smtp_encryption': self.aging_smtp_encryption or 'ssl',
                'smtp_user': self.aging_smtp_user,
                'smtp_pass': self.aging_smtp_pass or False,
                'from_filter': self.aging_smtp_user,
                'sequence': 1,
                'active': True,
            }
            if server:
                server.write(server_vals)
            else:
                MailServer.create(server_vals)

    def action_test_aging_smtp_connection(self):
        """Kiểm tra bắt tay kết nối SMTP với thông số đã nhập."""
        self.ensure_one()
        if not self.aging_smtp_host or not self.aging_smtp_user or not self.aging_smtp_pass:
            raise exceptions.UserError(_("Vui lòng nhập đầy đủ SMTP Server, Email gửi (User) và Mật khẩu trước khi kiểm tra!"))

        MailServer = self.env['ir.mail_server'].sudo()
        server = MailServer.search([('name', '=', 'Pipeline Aging SMTP')], limit=1)
        server_vals = {
            'name': 'Pipeline Aging SMTP',
            'smtp_host': self.aging_smtp_host,
            'smtp_port': self.aging_smtp_port or 465,
            'smtp_encryption': self.aging_smtp_encryption or 'ssl',
            'smtp_user': self.aging_smtp_user,
            'smtp_pass': self.aging_smtp_pass,
            'from_filter': self.aging_smtp_user,
            'sequence': 1,
            'active': True,
        }
        if server:
            server.write(server_vals)
        else:
            server = MailServer.create(server_vals)

        # Gọi hàm kiểm tra kết nối chuẩn của Odoo
        return server.test_smtp_connection()

    def action_send_test_aging_email(self):
        """Gửi 1 email cảnh báo Pipeline Aging thật ngay lập tức đến email nhận test."""
        self.ensure_one()
        recipient = self.aging_alert_recipient_email or self.aging_smtp_user
        if not recipient:
            raise exceptions.UserError(_("Vui lòng điền 'Email nhận cảnh báo thử nghiệm' hoặc 'Tài khoản / Email gửi' để nhận mail test!"))

        # Đồng bộ lưu cấu hình
        self.set_values()

        mail_server = self.env['ir.mail_server'].sudo().search([('name', '=', 'Pipeline Aging SMTP')], limit=1)
        mail_server_id = mail_server.id if mail_server else False

        # Lấy một số deal quá hạn mẫu để hiển thị trong email
        stale_leads = self.env['crm.lead'].search([
            ('active', '=', True),
            ('type', '=', 'opportunity'),
            ('is_stage_exceeded', '=', True),
        ], limit=5)

        team = self.env['crm.team'].search([], limit=1)
        template = self.env.ref('sgt_crm_pipeline_aging.email_template_stale_deals_manager', raise_if_not_found=False)

        if not template or not team:
            raise exceptions.UserError(_("Không tìm thấy mẫu Email Template hoặc Sales Team!"))

        email_values = {
            'email_to': recipient,
            'email_from': self.aging_smtp_user or (self.env.company.email or 'admin@example.com'),
            'mail_server_id': mail_server_id,
        }

        mail_id = template.with_context(
            manager_name=self.env.user.name,
            team_name=team.name,
            team_leads=stale_leads,
            stale_count=len(stale_leads),
            total_revenue=sum(stale_leads.mapped('expected_revenue')),
        ).send_mail(team.id, force_send=True, email_values=email_values)

        mail = self.env['mail.mail'].browse(mail_id)
        if mail.state == 'exception':
            raise exceptions.UserError(_("Gửi mail thất bại: %s\n\nVui lòng kiểm tra lại Host, Port, Email hoặc Mật khẩu ứng dụng.") % (mail.failure_reason or ''))

        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': _('Gửi Email thành công!'),
                'message': _('Đã gửi thành công email cảnh báo mẫu tới %s!') % recipient,
                'type': 'success',
                'sticky': False,
            }
        }

