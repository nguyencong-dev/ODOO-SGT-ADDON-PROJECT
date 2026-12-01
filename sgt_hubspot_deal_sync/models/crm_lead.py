import json
import logging
import os
from odoo import api, fields, models
from odoo.exceptions import UserError
from .hubspot_client import HubSpotClient

_logger = logging.getLogger(__name__)

class CrmLead(models.Model):
    _inherit = "crm.lead"

    x_hubspot_deal_id = fields.Char(string="HubSpot Deal ID", copy=False, readonly=True,)
    x_hubspot_sync_status = fields.Selection(
        [
            ("pending", "Pending"),
            ("success", "Success"),
            ("failed", "Failed"),
        ],
        string="HubSpot Sync Status", copy=False, readonly=True, index=True,
    )
    x_hubspot_sync_date = fields.Datetime(string="HubSpot Last Sync", copy=False, readonly=True,)
    x_hubspot_sync_error = fields.Text(string="HubSpot Sync Error", copy=False, readonly=True,)

    @api.model_create_multi
    def create(self, vals_list):
        records = super().create(vals_list)
        deals = records.filtered(lambda record: record.type == "opportunity")
        if deals:
            deals.with_context(skip_hubspot_queue=True).write({
                "x_hubspot_sync_status": "pending",
                "x_hubspot_sync_error": False,
            })
        return records

    def write(self, vals):
        result = super().write(vals)
        if self.env.context.get("skip_hubspot_queue"):
            return result

        watched_fields = {
            "name",
            "expected_revenue",
            "stage_id",
            "user_id",
            "partner_id",
            "type",
            "x_event",
            "x_event_location",
        }
        if watched_fields.intersection(vals.keys()):
            deals = self.filtered(lambda record: record.type == "opportunity")
            if deals:
                deals.with_context(skip_hubspot_queue=True).write({
                    "x_hubspot_sync_status": "pending",
                    "x_hubspot_sync_error": False,
                })
        return result

    def action_retry_hubspot_sync(self):
        for record in self:
            if record.type != "opportunity":
                raise UserError("Only CRM Deals can be synchronized.")
            record.with_context(skip_hubspot_queue=True).write({
                "x_hubspot_sync_status": "pending",
                "x_hubspot_sync_error": False,
            })
        return True

    def _hubspot_config(self, key, default=""):
        return self.env["ir.config_parameter"].sudo().get_param(f"sgt_hubspot_deal_sync.{key}", default)

    def _hubspot_json_config(self, key):
        raw = self._hubspot_config(key, "{}")
        try:
            value = json.loads(raw)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"Invalid HubSpot configuration: {key}") from exc

        if not isinstance(value, dict):
            raise ValueError(f"HubSpot configuration {key} must be an object")
        return value

    def _optional_field_text(self, field_name):
        if field_name not in self._fields:
            return None
        value = self[field_name]
        if not value:
            return None
        if hasattr(value, "display_name"):
            return value.display_name
        return str(value)

    def _build_hubspot_properties(self, client):
        self.ensure_one()
        pipeline_id = self._hubspot_config("pipeline_id")
        stage_map = self._hubspot_json_config("stage_map")
        owner_map = self._hubspot_json_config("owner_map")

        if not pipeline_id:
            raise ValueError("HubSpot pipeline_id is not configured")
        if not self.stage_id:
            raise ValueError("Odoo Deal has no CRM Stage")

        hubspot_stage = stage_map.get(str(self.stage_id.id))
        if not hubspot_stage:
            raise ValueError(
                f"No HubSpot stage mapping for "
                f"Odoo Stage {self.stage_id.id} ({self.stage_id.name})"
            )

        reference = f"{self.env.cr.dbname}:{self.id}"
        properties = {
            "dealname": self.name or f"Odoo Deal {self.id}",
            "amount": self.expected_revenue or 0,
            "pipeline": str(pipeline_id),
            "dealstage": str(hubspot_stage),
            "odoo_deal_ref": reference,
        }

        if self.user_id:
            hubspot_owner = owner_map.get(str(self.user_id.id))
            if not hubspot_owner:
                owner_email = self.user_id.email or self.user_id.login
                hubspot_owner = client.find_owner_by_email(owner_email)

            if hubspot_owner:
                properties["hubspot_owner_id"] = str(hubspot_owner)
            else:
                _logger.warning("No HubSpot Owner found for Odoo user %s", self.user_id.id)

        event = self._optional_field_text("x_event")
        if event is not None:
            properties["odoo_event"] = event

        event_location = self._optional_field_text("x_event_location")
        if event_location is not None:
            properties["odoo_event_location"] = event_location

        return properties, reference

    def _get_hubspot_contact_id(self):
        self.ensure_one()
        if not self.partner_id:
            return None

        partner = self.partner_id
        if "x_hubspot_contact_id" not in partner._fields:
            raise ValueError("Missing x_hubspot_contact_id on res.partner")

        hubspot_contact_id = partner.x_hubspot_contact_id
        if not hubspot_contact_id:
            raise ValueError(f"Odoo Contact {partner.id} has no HubSpot Contact ID")
        return str(hubspot_contact_id)

    def _sync_one_hubspot_deal(self):
        self.ensure_one()
        if self.type != "opportunity":
            return

        try:
            access_token = os.environ.get("HUBSPOT_ACCESS_TOKEN", "").strip()
            client = HubSpotClient(access_token)
            properties, reference = self._build_hubspot_properties(client)
            contact_id = self._get_hubspot_contact_id()
            hubspot_deal_id = self.x_hubspot_deal_id

            if not hubspot_deal_id:
                hubspot_deal_id = client.find_deal_by_reference(reference)

            if hubspot_deal_id:
                client.update_deal(hubspot_deal_id, properties)
                _logger.info("Updated HubSpot Deal %s", hubspot_deal_id)
            else:
                hubspot_deal_id = client.create_deal(properties)
                _logger.info("Created HubSpot Deal %s", hubspot_deal_id)

            self.with_context(skip_hubspot_queue=True).write({"x_hubspot_deal_id": hubspot_deal_id,})

            if contact_id:
                client.associate_contact(hubspot_deal_id, contact_id)

            self.with_context(skip_hubspot_queue=True).write({
                "x_hubspot_sync_status": "success",
                "x_hubspot_sync_date": fields.Datetime.now(),
                "x_hubspot_sync_error": False,
            })
            _logger.info("HubSpot Sync SUCCESS | Odoo Deal=%s | HubSpot Deal=%s",self.id, hubspot_deal_id,)
        except Exception as exc:
            error_message = str(exc)[:2000]
            self.with_context(skip_hubspot_queue=True).write({
                "x_hubspot_sync_status": "failed",
                "x_hubspot_sync_error": error_message,
            })
            _logger.exception("HubSpot Sync FAILED | Odoo Deal=%s", self.id)

    @api.model
    def _cron_sync_hubspot_deals(self):
        deals = self.sudo().search(
            [
                ("type", "=", "opportunity"),
                ("x_hubspot_sync_status", "=", "pending"),
            ],
            order="id asc",
            limit=10,
        )
        _logger.info("HubSpot Cron: found %s pending Deals", len(deals))
        for deal in deals:
            deal._sync_one_hubspot_deal()