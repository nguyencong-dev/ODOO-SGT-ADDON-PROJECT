import logging
from odoo import http
from odoo.http import request

_logger = logging.getLogger(__name__)

class SocialDealController(http.Controller):
    @http.route(
        "/social_deal/create", type="http", auth="public",
        methods=["POST"], csrf=False, cors="*",
    )
    def create_social_deal(self, **kwargs):
        received_api_key = request.httprequest.headers.get("X-API-Key")
        expected_api_key = request.env["ir.config_parameter"].sudo().get_param("sgt_social_crm.api_key")
        if not expected_api_key:
            return request.make_json_response(
                {"success": False, "error": "Social CRM API key is not configured"},
                status=500,
            )
        if received_api_key != expected_api_key:
            return request.make_json_response(
                {"success": False, "error": "Invalid API key"}, status=401,
            )
        data = request.httprequest.get_json(silent=True)
        if not data:
            return request.make_json_response(
                {"success": False, "error": "Invalid or empty JSON body"}, status=400,
            )
        deal_name = data.get("deal_name")
        social_platform = data.get("social_platform")
        if not deal_name:
            return request.make_json_response(
                {"success": False, "error": "deal_name is required"}, status=400,
            )
        if social_platform not in ("facebook", "tiktok"):
            return request.make_json_response(
                {
                    "success": False,
                    "error": ("social_platform must be " "'facebook' or 'tiktok'"),
                },
                status=400,
            )
        values = {
            "name": deal_name,
            "type": "opportunity",
            "contact_name": data.get("customer_name") or data.get("social_profile_name") or False,
            "phone": data.get("phone") or False,
            "email_from": data.get("email") or False,
            "x_social_platform": social_platform,
            "x_social_profile_name": data.get("social_profile_name") or False,
            "x_social_profile_url": data.get("social_profile_url") or False,
            "x_social_post_url": data.get("social_post_url") or False,
            "x_social_page_url": data.get("social_page_url") or False,
            "x_social_post_text": data.get("social_post_text") or False,
        }
        try:
            deal = request.env["crm.lead"].sudo().create(values)
            _logger.info(
                "Social CRM Deal created: " "ID=%s Platform=%s", deal.id, social_platform,
            )
            return request.make_json_response(
                {
                    "success": True,
                    "deal_id": deal.id,
                    "deal_name": deal.name,
                    "social_platform": deal.x_social_platform,
                },
                status=201,
            )
        except Exception as e:
            _logger.exception("Failed to create Social CRM Deal")
            return request.make_json_response(
                {"success": False, "error": str(e)}, status=500,
            )