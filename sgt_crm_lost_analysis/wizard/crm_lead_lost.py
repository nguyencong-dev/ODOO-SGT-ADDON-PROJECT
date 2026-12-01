from markupsafe import Markup
from odoo import api, fields, models, tools, _
from odoo.exceptions import UserError
from odoo.tools.mail import is_html_empty

class CrmLeadLost(models.TransientModel):
    _inherit = 'crm.lead.lost'

    # Enforce requirement on lost_reason_id
    lost_reason_id = fields.Many2one(
        'crm.lost.reason',
        string='Lost Reason / Lý do Lost',
        required=True
    )
    competitor_id = fields.Many2one(
        'crm.competitor',
        string='Competitor / Đối thủ cạnh tranh',
        help='Chọn hoặc tạo mới đối thủ đã thắng deal này (nếu có).'
    )
    lost_event = fields.Char(
        string='Event / Sự kiện liên quan',
        help='Tên hội thảo, sự kiện, chiến dịch diễn ra khi deal bị lost.'
    )

    def action_lost_reason_apply(self):
        """Enforce required reason, classify category via AI/keyword, and apply competitor/event."""
        self.ensure_one()
        if not self.lost_reason_id:
            raise UserError(_('Bắt buộc phải chọn lý do khi đánh dấu Lost.'))

        # Extract text from feedback HTML
        plain_notes = ""
        if not is_html_empty(self.lost_feedback):
            plain_notes = tools.html2plaintext(self.lost_feedback).strip()

        # Classify via AI or Keyword
        reason_name = self.lost_reason_id.name or ''
        category = self.env['crm.lead'].classify_lost_notes(plain_notes, reason_name=reason_name)

        # Write custom fields to leads
        vals_to_write = {
            'lost_reason_id': self.lost_reason_id.id,
            'competitor_id': self.competitor_id.id if self.competitor_id else False,
            'lost_event': self.lost_event or False,
            'lost_feedback_notes': plain_notes,
        }
        if category:
            vals_to_write['lost_category_id'] = category.id

        self.lead_ids.write(vals_to_write)

        return super().action_lost_reason_apply()
