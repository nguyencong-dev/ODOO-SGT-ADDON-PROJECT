# -*- coding: utf-8 -*-
from odoo.tests.common import TransactionCase, tagged

from ..services.validation_service import ValidationService


@tagged("post_install", "-at_install", "ai_crm_agent")
class TestValidationService(TransactionCase):
    def setUp(self):
        super().setUp()
        self.fields_spec = [
            {
                "key": "company_name",
                "label": "Company Name",
                "data_type": "string",
                "required": True,
                "research_priority": "high",
                "active": True,
            },
            {
                "key": "website",
                "label": "Website",
                "data_type": "url",
                "required": True,
                "research_priority": "high",
                "active": True,
            },
            {
                "key": "email",
                "label": "Email",
                "data_type": "email",
                "required": False,
                "research_priority": "high",
                "active": True,
            },
            {
                "key": "products",
                "label": "Products",
                "data_type": "list",
                "required": False,
                "research_priority": "normal",
                "active": True,
            },
        ]
        self.pages = [
            {
                "page_id": 1,
                "normalized_url": "https://example.com",
                "page_title": "Example Corp",
                "cleaned_content": "Welcome to Example Corp. Industrial Pumps and Valves.",
                "metadata": {},
                "structured_data": [],
                "contact_info": {},
            }
        ]

    def test_normalization_and_grounded_evidence(self):
        raw_data = {
            "company_name": "  Example   Corp  ",
            "website": None,
            "email": "fake@example.com",
            "products": ["Industrial Pumps", "industrial pumps", "Valves"],
        }
        normalized = ValidationService.normalize_extracted_data(
            raw_data, self.fields_spec, input_website_url="https://example.com"
        )
        self.assertEqual(normalized["company_name"], "Example Corp")
        self.assertEqual(normalized["website"], "https://example.com/")
        self.assertEqual(normalized["products"], ["Industrial Pumps", "Valves"])

        evidence = [
            {
                "field_key": "company_name",
                "page_id": 1,
                "source_url": "https://example.com",
                "quote": "Example Corp",
            },
            # Hallucinated quote not present in page 1
            {
                "field_key": "email",
                "page_id": 1,
                "source_url": "https://example.com",
                "quote": "fake@example.com",
            },
        ]
        verified = ValidationService.verify_evidence(evidence, self.fields_spec, self.pages)
        self.assertEqual(verified[0]["verification_status"], "verified")
        self.assertEqual(verified[1]["verification_status"], "unverified")

        result = ValidationService.validate_extraction(
            normalized, self.fields_spec, verified, input_website_url="https://example.com"
        )
        self.assertTrue(result["required_valid"])
        self.assertEqual(result["fields"]["company_name"]["status"], "valid")
        self.assertEqual(result["fields"]["website"]["status"], "valid")
        self.assertEqual(result["fields"]["email"]["status"], "unverified")
        self.assertEqual(result["missing_fields"][0]["key"], "email")
