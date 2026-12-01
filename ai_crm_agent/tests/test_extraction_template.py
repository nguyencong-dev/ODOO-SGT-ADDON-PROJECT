# -*- coding: utf-8 -*-
import json
from odoo.exceptions import ValidationError
from odoo.tests.common import TransactionCase, tagged


@tagged("post_install", "-at_install", "ai_crm_agent")
class TestExtractionTemplate(TransactionCase):
    def test_default_template_and_snapshot(self):
        template = self.env.ref("ai_crm_agent.template_general_company")
        self.assertEqual(template.code, "general_company_info")
        self.assertGreaterEqual(len(template.field_ids), 20)

        snapshot = template.get_snapshot()
        self.assertEqual(snapshot["template_id"], template.id)
        keys = {f["key"] for f in snapshot["fields"]}
        self.assertIn("company_name", keys)
        self.assertIn("email", keys)

        schema = json.loads(template.json_schema_preview)
        self.assertIn("company_name", schema["properties"]["data"]["properties"])

        full_tpl = self.env.ref("ai_crm_agent.template_full_crm_lead")
        self.assertEqual(full_tpl.code, "full_crm_lead_profile")
        full_keys = {f["key"] for f in full_tpl.get_snapshot()["fields"]}
        for expected in (
            "mobile",
            "salutation",
            "contact_firstname",
            "contact_lastname",
            "product_category",
            "tags",
            "whatsapp_url",
            "additional_notes",
        ):
            self.assertIn(expected, full_keys)

    def test_duplicate_field_key_raises_validation_error(self):
        template = self.env["ai.extraction.template"].create({
            "name": "Custom Template",
            "code": "custom_test_tpl",
        })
        self.env["ai.extraction.field"].create({
            "template_id": template.id,
            "key": "company_name",
            "label": "Company Name",
            "data_type": "string",
        })
        with self.assertRaises(Exception):
            with self.env.cr.savepoint():
                self.env["ai.extraction.field"].create({
                    "template_id": template.id,
                    "key": "company_name",
                    "label": "Duplicate Key",
                    "data_type": "string",
                })

    def test_invalid_validation_rule_rejected(self):
        template = self.env["ai.extraction.template"].create({
            "name": "Rule Template",
            "code": "rule_test_tpl",
        })
        with self.assertRaises(ValidationError):
            self.env["ai.extraction.field"].create({
                "template_id": template.id,
                "key": "custom_field",
                "label": "Custom Field",
                "data_type": "string",
                "validation_rule": {"exec": "bad()"},
            })
