# -*- coding: utf-8 -*-
from odoo.tests.common import TransactionCase, tagged

from ..services.schema_service import SchemaService


@tagged("post_install", "-at_install", "ai_crm_agent")
class TestSchemaService(TransactionCase):
    def test_generate_dynamic_json_schema(self):
        fields_spec = [
            {
                "key": "company_name",
                "label": "Company Name",
                "data_type": "string",
                "required": True,
                "active": True,
                "target_field_name": "partner_name",
            },
            {
                "key": "products",
                "label": "Products",
                "data_type": "list",
                "required": False,
                "active": True,
            },
            {
                "key": "inactive_field",
                "label": "Inactive",
                "data_type": "string",
                "required": False,
                "active": False,
            },
        ]
        schema = SchemaService.generate_json_schema(fields_spec)
        data_schema = schema["properties"]["data"]
        self.assertEqual(set(data_schema["required"]), {"company_name", "products"})
        self.assertFalse(data_schema["additionalProperties"])
        self.assertEqual(data_schema["properties"]["company_name"]["type"], ["string", "null"])
        self.assertEqual(data_schema["properties"]["products"]["type"], ["array", "null"])
        self.assertNotIn("inactive_field", data_schema["properties"])

    def test_reject_invalid_field_key_and_forbidden_mapping(self):
        with self.assertRaises(ValueError):
            SchemaService.validate_field_key("Invalid-Key")
        with self.assertRaises(ValueError):
            SchemaService.validate_crm_mapping("user_id", "string")
        with self.assertRaises(ValueError):
            SchemaService.validate_crm_mapping("email_from", "integer")
        with self.assertRaises(ValueError):
            SchemaService.validate_validation_rule({"python_expr": "1+1"}, "string")
