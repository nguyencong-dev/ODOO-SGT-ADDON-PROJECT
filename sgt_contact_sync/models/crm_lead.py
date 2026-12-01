import logging
import xmlrpc.client
from odoo import fields, models, _
from odoo.exceptions import UserError

_logger = logging.getLogger(__name__)

CUSTOM_FIELD_MAPPING = {
    "x_firstname": "x_custome_fields_firstname",
    "x_lastname": "x_custome_fields_lastname",
    "x_mobilephone": "x_custome_fields_mobilephone",
    "x_jobtitle": "x_custome_fields_jobtitle",
    "x_website": "x_website",
    "x_salutation": "x_custome_fields_salutation",
    "x_country": "x_custome_fields_sgt_country",
    "x_getfly_id": "x_id",
    "x_notes": "x_custome_fields_notes",
    "x_product_category": "x_custome_fields_product_category",
    "x_product_details": "x_custome_fields_product_details",
    "x_fb_industry": "x_custome_fields_fb_industry",
    "x_url_zalo_group": "x_custome_fields_url_zalo_group",
    "x_url_whatsapp_group": "x_custome_fields_url_whatsapp_group",
    "x_url_fb_profile": "x_custome_fields_url_fb_profile",
    "x_type_contact": "x_custome_fields_type_contact",
    "x_event": "x_custome_fields_event",
    "x_event_location": "x_custome_fields_event_location",
    "x_email_report": "x_custome_fields_email_report",
}

class CrmLead(models.Model):
    _inherit = "crm.lead"
    mobile = fields.Char(string="Mobile")
    x_firstname = fields.Char(string="First Name")
    x_lastname = fields.Char(string="Last Name")
    x_salutation = fields.Char(string="Salutation")
    x_getfly_id = fields.Char(string="GetFly ID")
    x_product_category = fields.Char(string="Product Category")
    x_product_details = fields.Text(string="Product Details")
    x_fb_industry = fields.Char(string="FB Industry")
    x_url_zalo_group = fields.Char(string="Zalo Group URL")
    x_url_whatsapp_group = fields.Char(string="WhatsApp Group URL")
    x_url_fb_profile = fields.Char(string="Facebook Profile URL")
    x_type_contact = fields.Char(string="Contact Type")
    x_email_report = fields.Char(string="Email Report")

    def _build_remote_custom_vals(self, remote_models, database, uid, password,):
        self.ensure_one()
        remote_fields = remote_models.execute_kw(
            database, uid, password, "res.partner", "fields_get", [],
            {"attributes": ["type", "string",]},
        )
        custom_vals = {}
        for local_field_name, remote_field_name in CUSTOM_FIELD_MAPPING.items():
            if local_field_name not in self._fields:
                _logger.warning("Skip mapping: local field %s does not exist", local_field_name,)
                continue
            if remote_field_name not in remote_fields:
                _logger.warning("Skip mapping: remote field %s does not exist", remote_field_name,)
                continue
            value = self[local_field_name]
            local_field = self._fields[local_field_name]
            remote_field = remote_fields[remote_field_name]
            remote_type = remote_field.get("type")
            try:
                if local_field.type == "many2one":
                    value = value.display_name if value else False
                elif local_field.type in ("many2many", "one2many"):
                    value = (", ".join(value.mapped("display_name")) if value else False)
                if value is not False and value is not None:
                    if remote_type in ("char", "text", "html"):
                        value = str(value)
                    elif remote_type == "integer":
                        value = int(value)
                    elif remote_type in ("float", "monetary"):
                        value = float(value)
                    elif remote_type == "boolean":
                        value = bool(value)
                    elif remote_type == "date":
                        value = fields.Date.to_string(value)
                    elif remote_type == "datetime":
                        value = fields.Datetime.to_string(value)
                    elif remote_type == "selection":
                        value = str(value)
                    elif remote_type in ("many2one", "many2many", "one2many",):
                        _logger.warning(
                            "Skip relational remote field %s "
                            "because IDs between Odoo1/Odoo2 cannot "
                            "be mapped directly",
                            remote_field_name,
                        )
                        continue
                custom_vals[remote_field_name] = value
            except (ValueError, TypeError) as e:
                _logger.warning(
                    "Cannot map %s -> %s. Value=%s. Error=%s",
                    local_field_name, remote_field_name, value, e,
                )
        return custom_vals

    def _prepare_contact_values(self):
        self.ensure_one()
        return {
            "name": self.contact_name or self.partner_name or self.name,
            "phone": self.phone,
            "mobile": self.mobile,
            "email": self.email_from,
        }

    def _sync_local_contact(self, values):
        partner = self.env["res.partner"].search([("phone", "=", self.phone)], limit=1)
        if partner:
            partner.write(values)
        else:
            partner = self.env["res.partner"].create(values)
        return partner

    def _sync_remote_contact(self, values):
        self.ensure_one()
        remote = self.env["sgt.remote.odoo"].search([("active", "=", True)], limit=1)
        if not remote:
            raise UserError("Không tìm thấy cấu hình Odoo2 đang Active.")
        try:
            url = remote.url.rstrip("/")
            common = xmlrpc.client.ServerProxy(f"{url}/xmlrpc/2/common")
            uid = common.authenticate(remote.database, remote.username, remote.password, {})
            if not uid:
                raise UserError("Đăng nhập Odoo2 thất bại. " "Kiểm tra username/password.")
            models_api = xmlrpc.client.ServerProxy(f"{url}/xmlrpc/2/object")
            custom_values = self._build_remote_custom_vals(
                remote_models=models_api, database=remote.database,
                uid=uid, password=remote.password,
            )
            remote_values = values.copy()
            remote_values.update(custom_values)
            _logger.info("Sync Odoo2 Contact values: %s", remote_values,)
            partner_ids = models_api.execute_kw(
                remote.database, uid, remote.password, "res.partner", "search",
                [[["phone", "=", self.phone]]], {"limit": 1}
            )
            if partner_ids:
                models_api.execute_kw(
                    remote.database, uid, remote.password, "res.partner", "write",
                    [partner_ids, remote_values,]
                )
                _logger.info("Updated Odoo2 Contact ID: %s", partner_ids[0],)
                return partner_ids[0]
            partner_id = models_api.execute_kw(
                remote.database, uid, remote.password, "res.partner", "create",
                [remote_values]
            )
            _logger.info("Created Odoo2 Contact ID: %s", partner_id,)
            return partner_id
        except UserError:
            raise
        except Exception as e:
            _logger.exception("Error syncing Contact to Odoo2")
            raise UserError(f"Không thể đồng bộ Contact sang Odoo2: {str(e)}")
            remote = self.env["sgt.remote.odoo"].search([("active", "=", True)], limit=1)
            if not remote:
                raise UserError("Không tìm thấy cấu hình Odoo2 đang Active.")
            try:
                url = remote.url.rstrip("/")
                common = xmlrpc.client.ServerProxy(f"{url}/xmlrpc/2/common")
                uid = common.authenticate(remote.database, remote.username, remote.password, {})
                if not uid:
                    raise UserError("Đăng nhập Odoo2 thất bại. Kiểm tra username/password.")
                models_api = xmlrpc.client.ServerProxy(f"{url}/xmlrpc/2/object")
                partner_ids = models_api.execute_kw(
                    remote.database, uid, remote.password, "res.partner", "search",
                    [[["phone", "=", self.phone]]], {"limit": 1}
                )
                if partner_ids:
                    models_api.execute_kw(
                        remote.database, uid, remote.password, "res.partner", "write",
                        [partner_ids, values]
                    )
                    return partner_ids[0]
                partner_id = models_api.execute_kw(
                    remote.database, uid, remote.password, "res.partner", "create",
                    [values]
                )
                return partner_id
            except UserError:
                raise
            except Exception as e:
                raise UserError(f"Không thể đồng bộ Contact sang Odoo2: {str(e)}")

    def action_sync_contact_odoo(self):
        self.ensure_one()
        if not self.phone:
            raise UserError("Lead phải có Phone để đồng bộ Contact.")
        values = self._prepare_contact_values()
        local_partner = self._sync_local_contact(values)
        remote_partner_id = self._sync_remote_contact(values)
        return {
            "type": "ir.actions.client",
            "tag": "display_notification",
            "params": {
                "title": "Đồng bộ thành công",
                "message": (
                    f"Odoo1 Contact ID: {local_partner.id} - "
                    f"Odoo2 Contact ID: {remote_partner_id}"
                ),
                "type": "success",
                "sticky": False,
            },
        }