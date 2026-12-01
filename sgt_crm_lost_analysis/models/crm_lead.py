import json
import logging
import re
import requests
from odoo import api, fields, models, _

_logger = logging.getLogger(__name__)

class CrmLead(models.Model):
    _inherit = 'crm.lead'

    competitor_id = fields.Many2one(
        'crm.competitor',
        string='Competitor / Đối thủ',
        tracking=True,
        index=True
    )
    lost_category_id = fields.Many2one(
        'crm.lost.category',
        string='Lost Category / Nhóm nguyên nhân',
        tracking=True,
        index=True
    )
    lost_event = fields.Char(
        string='Event / Sự kiện',
        tracking=True,
        index=True
    )
    lost_feedback_notes = fields.Text(
        string='Lost Closing Notes / Ghi chú Lost'
    )

    def action_set_lost(self, **kwargs):
        """Allow passing competitor_id, lost_event, lost_feedback_notes directly."""
        competitor_id = kwargs.pop('competitor_id', None)
        lost_event = kwargs.pop('lost_event', None)
        lost_feedback_notes = kwargs.pop('lost_feedback_notes', None)
        lost_category_id = kwargs.pop('lost_category_id', None)

        res = super().action_set_lost(**kwargs)

        vals = {}
        if competitor_id is not None:
            vals['competitor_id'] = competitor_id
        if lost_event is not None:
            vals['lost_event'] = lost_event
        if lost_feedback_notes is not None:
            vals['lost_feedback_notes'] = lost_feedback_notes
        if lost_category_id is not None:
            vals['lost_category_id'] = lost_category_id

        if vals:
            self.write(vals)

        return res

    @api.model
    def classify_lost_notes(self, text, reason_name=""):
        """Classify lost notes using AI or Rule-based Keywords.
        Returns crm.lost.category record (or empty recordset).
        """
        combined_text = f"{reason_name or ''} {text or ''}".strip()
        if not combined_text:
            return self.env['crm.lost.category'].browse()

        ICP = self.env['ir.config_parameter'].sudo()
        method = ICP.get_param('sgt_crm_lost.lost_analysis_method', 'keyword')
        api_key = ICP.get_param('sgt_crm_lost.lost_ai_api_key', '').strip()
        provider = ICP.get_param('sgt_crm_lost.lost_ai_provider', 'gemini')
        model = ICP.get_param('sgt_crm_lost.lost_ai_model', '').strip()

        categories = self.env['crm.lost.category'].search([('active', '=', True)], order='sequence, id')
        if not categories:
            return self.env['crm.lost.category'].browse()

        if method == 'ai' and api_key:
            try:
                matched_category = self._classify_with_ai(combined_text, categories, provider, api_key, model)
                if matched_category:
                    return matched_category
            except Exception as e:
                _logger.warning("AI classification failed: %s. Falling back to keyword matching.", e)

        # Fallback to rule-based keyword matching
        return self._classify_with_keywords(combined_text, categories)

    @api.model
    def _classify_with_keywords(self, text, categories):
        """Scan text for keywords and assign highest match."""
        text_lower = text.lower()
        best_category = None
        highest_score = 0

        for cat in categories:
            if not cat.keywords:
                continue
            keywords = [k.strip().lower() for k in cat.keywords.split(',') if k.strip()]
            score = 0
            for kw in keywords:
                if kw in text_lower:
                    score += max(1, len(kw.split()))

            if score > highest_score:
                highest_score = score
                best_category = cat

        if best_category and highest_score > 0:
            return best_category

        other_cat = categories.filtered(lambda c: (c.code and c.code.lower() == 'other') or 'khác' in (c.name or '').lower())
        if other_cat:
            return other_cat[0]

        return categories[0] if categories else self.env['crm.lost.category'].browse()

    @api.model
    def _classify_with_ai(self, text, categories, provider, api_key, model):
        """Call AI provider (Gemini or OpenAI) to categorize text."""
        cat_list = [f"- {c.name} (Code: {c.code or c.id}): {c.description or ''}" for c in categories]
        category_options = "\n".join(cat_list)
        prompt = (
            f"You are a CRM deal analysis assistant. Classify the following lost deal notes into EXACTLY ONE of these categories:\n"
            f"{category_options}\n\n"
            f"Deal Lost Reason & Notes:\n\"{text}\"\n\n"
            f"Reply with ONLY the exact Category Name or Code from the list. Do not include quotes or extra words."
        )

        reply = ""
        if provider == 'gemini':
            clean_model = (model or "gemini-2.5-flash").replace("models/", "").strip()
            endpoints = [
                f"https://generativelanguage.googleapis.com/v1beta/models/{clean_model}:generateContent?key={api_key}",
                f"https://generativelanguage.googleapis.com/v1/models/{clean_model}:generateContent?key={api_key}",
            ]
            payload = {
                "contents": [{"parts": [{"text": prompt}]}],
                "generationConfig": {
                    "temperature": 0.1,
                    "maxOutputTokens": 30
                }
            }
            for url in endpoints:
                try:
                    res = requests.post(url, json=payload, headers={'Content-Type': 'application/json'}, timeout=6)
                    if res.status_code == 200:
                        data = res.json()
                        candidates = data.get('candidates', [])
                        if candidates:
                            parts = candidates[0].get('content', {}).get('parts', [])
                            if parts:
                                reply = parts[0].get('text', '').strip()
                                break
                    else:
                        _logger.warning("Gemini API error (%s): %s", res.status_code, res.text)
                except Exception as e:
                    _logger.warning("Gemini request exception: %s", e)

        elif provider == 'openai':
            clean_model = (model or "gpt-4o-mini").strip()
            url = "https://api.openai.com/v1/chat/completions"
            headers = {
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json"
            }
            payload = {
                "model": clean_model,
                "messages": [
                    {"role": "system", "content": "You are a CRM categorization assistant."},
                    {"role": "user", "content": prompt}
                ],
                "temperature": 0.1,
                "max_tokens": 30
            }
            res = requests.post(url, json=payload, headers=headers, timeout=6)
            if res.status_code == 200:
                data = res.json()
                reply = data['choices'][0]['message']['content'].strip()
            else:
                _logger.warning("OpenAI API error (%s): %s", res.status_code, res.text)

        if reply:
            reply_clean = reply.strip().strip('"').strip("'").lower()
            for cat in categories:
                if (cat.name and cat.name.lower() == reply_clean) or (cat.code and cat.code.lower() == reply_clean):
                    return cat
                if cat.name and cat.name.lower() in reply_clean:
                    return cat

        return None
