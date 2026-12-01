import requests
from odoo import api, fields, models, _
from odoo.exceptions import UserError

class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    lost_analysis_method = fields.Selection(
        [
            ('keyword', 'Keyword Matching (Rule-based / Miễn phí)'),
            ('ai', 'AI Integration (Google Gemini / OpenAI)'),
        ],
        string='Phương thức phân loại Lost Deal',
        default='keyword',
        config_parameter='sgt_crm_lost.lost_analysis_method',
        help='Chọn phương thức tự động phân nhóm nguyên nhân deal lost.'
    )
    lost_ai_provider = fields.Selection(
        [
            ('gemini', 'Google Gemini'),
            ('openai', 'OpenAI (ChatGPT)'),
        ],
        string='Nhà cung cấp AI',
        default='gemini',
        config_parameter='sgt_crm_lost.lost_ai_provider'
    )
    lost_ai_api_key = fields.Char(
        string='AI API Key',
        config_parameter='sgt_crm_lost.lost_ai_api_key',
        help='API Key từ Google AI Studio hoặc OpenAI Platform.'
    )
    lost_ai_model = fields.Char(
        string='AI Model Name',
        default='gemini-2.5-flash',
        config_parameter='sgt_crm_lost.lost_ai_model',
        help='VD: gemini-2.5-flash, gemini-2.0-flash, gemini-1.5-flash-latest hoặc gpt-4o-mini'
    )

    def action_test_lost_ai_connection(self):
        """Test the connection with the given API key and list available models on error."""
        self.ensure_one()
        api_key = (self.lost_ai_api_key or self.env['ir.config_parameter'].sudo().get_param('sgt_crm_lost.lost_ai_api_key', '')).strip()
        if not api_key:
            raise UserError(_('Vui lòng nhập API Key trước khi kiểm tra kết nối.'))

        provider = self.lost_ai_provider or 'gemini'
        raw_model = (self.lost_ai_model or ('gemini-2.5-flash' if provider == 'gemini' else 'gpt-4o-mini')).strip()
        # Clean potential 'models/' prefix
        model = raw_model.replace('models/', '').strip()

        try:
            if provider == 'gemini':
                # Try v1beta then v1
                endpoints = [
                    f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}",
                    f"https://generativelanguage.googleapis.com/v1/models/{model}:generateContent?key={api_key}",
                ]
                payload = {
                    "contents": [{"parts": [{"text": "Hello, respond with OK"}]}],
                    "generationConfig": {"maxOutputTokens": 10}
                }
                last_res = None
                for url in endpoints:
                    res = requests.post(url, json=payload, headers={'Content-Type': 'application/json'}, timeout=8)
                    last_res = res
                    if res.status_code == 200:
                        return {
                            'type': 'ir.actions.client',
                            'tag': 'display_notification',
                            'params': {
                                'title': _('Kết nối thành công!'),
                                'message': _('Google Gemini API (%s) hoạt động rất tốt.', model),
                                'type': 'success',
                                'sticky': False
                            }
                        }

                # If failed, fetch available models for this user's API key
                try:
                    list_url = f"https://generativelanguage.googleapis.com/v1beta/models?key={api_key}"
                    list_res = requests.get(list_url, timeout=5)
                    if list_res.status_code == 200:
                        models_data = list_res.json().get('models', [])
                        valid_models = [
                            m['name'].replace('models/', '')
                            for m in models_data
                            if 'generateContent' in m.get('supportedGenerationMethods', [])
                            and 'gemini' in m['name']
                        ]
                        if valid_models:
                            sample_models = ", ".join(valid_models[:5])
                            raise UserError(_(
                                "Model '%s' không tồn tại hoặc chưa được bật cho API Key này.\n\n"
                                "Các model Gemini khả dụng cho API Key của bạn là:\n👉 %s\n\n"
                                "Vui lòng copy 1 trong các tên trên vào ô 'AI Model Name'.",
                                model, sample_models
                            ))
                except UserError:
                    raise
                except Exception:
                    pass

                err = last_res.json().get('error', {}).get('message', last_res.text) if last_res else 'Unknown error'
                raise UserError(_('Lỗi kết nối Gemini (%s): %s', last_res.status_code if last_res else '404', err))

            elif provider == 'openai':
                url = "https://api.openai.com/v1/chat/completions"
                headers = {
                    "Authorization": f"Bearer {api_key}",
                    "Content-Type": "application/json"
                }
                payload = {
                    "model": model,
                    "messages": [{"role": "user", "content": "Hello, respond with OK"}],
                    "max_tokens": 10
                }
                res = requests.post(url, json=payload, headers=headers, timeout=8)
                if res.status_code == 200:
                    return {
                        'type': 'ir.actions.client',
                        'tag': 'display_notification',
                        'params': {
                            'title': _('Kết nối thành công!'),
                            'message': _('OpenAI API (%s) hoạt động tốt.', model),
                            'type': 'success',
                            'sticky': False
                        }
                    }
                else:
                    err = res.json().get('error', {}).get('message', res.text)
                    raise UserError(_('Lỗi kết nối OpenAI (%s): %s', res.status_code, err))

        except requests.exceptions.RequestException as e:
            raise UserError(_('Không thể kết nối đến máy chủ AI: %s', str(e)))
