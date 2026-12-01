# -*- coding: utf-8 -*-
from odoo import SUPERUSER_ID, api


GENERAL_DEFAULT_CRM_TARGETS = {
    "ai_crm_agent.field_general_industry": "x_fb_industry",
    "ai_crm_agent.field_general_business_type": "x_type_contact",
    "ai_crm_agent.field_general_products": "x_product_details",
    "ai_crm_agent.field_general_services": "x_product_details",
    "ai_crm_agent.field_general_facebook_url": "x_url_fb_profile",
    "ai_crm_agent.field_general_zalo_url": "x_url_zalo_group",
}


def migrate(cr, version):
    """Link previously unmapped default extraction fields to installed crm.lead targets if still unset."""
    env = api.Environment(cr, SUPERUSER_ID, {})
    IrModelFields = env["ir.model.fields"]
    for xml_id, crm_field_name in GENERAL_DEFAULT_CRM_TARGETS.items():
        field_rec = env.ref(xml_id, raise_if_not_found=False)
        if not field_rec or field_rec.target_field_id:
            continue
        crm_field = IrModelFields.search(
            [("model", "=", "crm.lead"), ("name", "=", crm_field_name)],
            limit=1,
        )
        if crm_field:
            field_rec.write({"target_field_id": crm_field.id})
