# -*- coding: utf-8 -*-
from unittest.mock import patch

from odoo.exceptions import AccessError, ValidationError
from odoo.tests.common import TransactionCase, tagged

from ..exceptions.extraction_exceptions import AICRMError
from ..services.crm_service import CRMService


@tagged("post_install", "-at_install", "ai_crm_agent")
class TestCrmMapping(TransactionCase):
    def setUp(self):
        super().setUp()
        self.crm_user = self.env["res.users"].with_context(no_reset_password=True).create({
            "name": "CRM Salesperson",
            "login": "crm_sales_test",
            "email": "sales@company.test",
            "group_ids": [(6, 0, [
                self.env.ref("sales_team.group_sale_salesman").id,
                self.env.ref("ai_crm_agent.group_ai_crm_user").id,
            ])],
        })
        self.no_crm_user = self.env["res.users"].with_context(no_reset_password=True).create({
            "name": "AI Only User",
            "login": "ai_only_user_test",
            "email": "aionly@company.test",
            "group_ids": [(6, 0, [
                self.env.ref("ai_crm_agent.group_ai_crm_user").id,
            ])],
        })
        self.default_tpl = self.env.ref("ai_crm_agent.template_general_company")

    def test_crm_mapping_escaping_relational_and_idempotent_lead_creation(self):
        Job = self.env["ai.extraction.job"].with_user(self.crm_user)
        with patch("odoo.addons.ai_crm_agent.models.extraction_job.validate_and_pin_url", return_value=("viettech.com", "93.184.216.34")):
            started = Job.action_start("https://viettech.com", self.default_tpl.id)
        job = Job.browse(started["job_id"])

        job.with_context(ai_crm_internal_write=True).write({
            "state": "reviewing",
            "progress": 100,
            "extracted_data": {
                "company_name": "VietTech Solutions",
                "website": "https://viettech.com/",
                "company_description": "<script>alert(1)</script> Industrial IoT platform.",
                "email": "sales@viettech.com",
                "phone": "+84 28 3811 2233",
                "country": "Vietnam",
                "city": "Ho Chi Minh City",
                "tax_code": "0312345678",
                "industry": "Software & IoT",
            },
        })

        res = job.action_create_lead()
        self.assertTrue(res["created"])
        lead = self.env["crm.lead"].browse(res["lead_id"])
        self.assertEqual(lead.name, "Website Lead - VietTech Solutions")
        self.assertEqual(lead.type, "lead")
        self.assertEqual(lead.partner_name, "VietTech Solutions")
        self.assertEqual(lead.email_from, "sales@viettech.com")
        self.assertEqual(lead.country_id.code, "VN")
        self.assertTrue(lead.ai_generated)
        self.assertEqual(lead.ai_extraction_job_id.id, job.id)
        # Script tags from website must be HTML-escaped before storing in Html description
        self.assertNotIn("<script>", str(lead.description))
        self.assertIn("&lt;script&gt;", str(lead.description))
        self.assertEqual(job.state, "completed")
        self.assertEqual(job.confirmed_by.id, self.crm_user.id)

    def test_missing_required_field_blocks_lead_creation_preserving_state(self):
        Job = self.env["ai.extraction.job"].with_user(self.crm_user)
        with patch("odoo.addons.ai_crm_agent.models.extraction_job.validate_and_pin_url", return_value=("missingname.com", "93.184.216.34")):
            started = Job.action_start("https://missingname.com", self.default_tpl.id)
        job = Job.browse(started["job_id"])
        job.with_context(ai_crm_internal_write=True).write({
            "state": "reviewing",
            "extracted_data": {"company_name": None, "website": "https://missingname.com/"},
            "reviewed_data": {"company_name": None, "website": "https://missingname.com/", "email": "hi@missingname.com"},
        })

        with self.assertRaises(ValidationError):
            job.action_create_lead()

        self.assertEqual(job.state, "reviewing")
        self.assertFalse(job.lead_id)
        self.assertEqual(job.reviewed_data["email"], "hi@missingname.com")

    def test_user_without_crm_create_rights_cannot_bypass_security(self):
        Job = self.env["ai.extraction.job"].with_user(self.no_crm_user)
        with patch("odoo.addons.ai_crm_agent.models.extraction_job.validate_and_pin_url", return_value=("norights.com", "93.184.216.34")):
            started = Job.action_start("https://norights.com", self.default_tpl.id)
        job = Job.browse(started["job_id"])
        job.with_context(ai_crm_internal_write=True).write({
            "state": "reviewing",
            "extracted_data": {"company_name": "NoRights Co", "website": "https://norights.com/"},
        })

        with self.assertRaises(AccessError):
            job.action_create_lead()

    def test_crm_allowlist_blocks_disallowed_target_field(self):
        Job = self.env["ai.extraction.job"].with_user(self.crm_user)
        with patch("odoo.addons.ai_crm_agent.models.extraction_job.validate_and_pin_url", return_value=("safe.com", "93.184.216.34")):
            started = Job.action_start("https://safe.com", self.default_tpl.id)
        job = Job.browse(started["job_id"])
        # Simulate tampered snapshot with disallowed technical CRM field `active` or `user_id`
        bad_snap = dict(job.template_snapshot)
        bad_snap["fields"] = [{"key": "company_name", "label": "Name", "data_type": "string", "target_field_name": "team_id", "active": True}]
        job.with_context(ai_crm_internal_write=True).write({"template_snapshot": bad_snap})

        with self.assertRaises(AICRMError):
            CRMService(self.env).build_crm_lead_vals(job, {"company_name": "Test"})

    def test_full_crm_template_tags_and_appended_notes_notes_mapping(self):
        full_tpl = self.env.ref("ai_crm_agent.template_full_crm_lead")
        self.assertEqual(full_tpl.code, "full_crm_lead_profile")

        Job = self.env["ai.extraction.job"].with_user(self.crm_user)
        with patch("odoo.addons.ai_crm_agent.models.extraction_job.validate_and_pin_url", return_value=("chemco.vn", "93.184.216.34")):
            started = Job.action_start("https://chemco.vn", full_tpl.id)
        job = Job.browse(started["job_id"])
        job.with_context(ai_crm_internal_write=True).write({
            "state": "reviewing",
            "progress": 100,
            "extracted_data": {
                "company_name": "ChemCo Vietnam",
                "website": "https://chemco.vn/",
                "email": "sales@chemco.vn",
                "phone": "+84 24 3888 9999",
                "tags": ["Chemicals", "B2B Exporter"],
                "company_description": "Industrial chemical importer.",
                "additional_notes": "ISO 9001:2015 certified warehouse in Hai Phong.",
                "tax_code": "0109998887",
                "linkedin_url": "https://www.linkedin.com/company/chemco-vn",
            },
        })

        res = job.action_create_lead()
        self.assertTrue(res["created"])
        lead = self.env["crm.lead"].browse(res["lead_id"])
        tag_names = set(lead.tag_ids.mapped("name"))
        self.assertEqual(tag_names, {"Chemicals", "B2B Exporter"})
        desc = str(lead.description)
        self.assertIn("Industrial chemical importer.", desc)
        self.assertIn("Addnotes / Extra Details", desc)
        self.assertIn("0109998887", desc)
        self.assertIn("https://www.linkedin.com/company/chemco-vn", desc)

    def test_text_field_merging_and_contact_name_backfill(self):
        from odoo.addons.ai_crm_agent.services.crawler_service import CrawlerService

        Job = self.env["ai.extraction.job"].with_user(self.crm_user)
        with patch("odoo.addons.ai_crm_agent.models.extraction_job.validate_and_pin_url", return_value=("sgtchem.com", "93.184.216.34")):
            started = Job.action_start("https://sgtchem.com", self.default_tpl.id)
        job = Job.browse(started["job_id"])

        class _MockField:
            def __init__(self, ftype):
                self.type = ftype

        # Inject virtual SGT custom fields into build_crm_lead_vals view of crm.lead._fields
        # so multi-list text formatting and firstname/lastname backfill are verified even without sgt_* addons.
        custom_snap = {
            "template_id": self.default_tpl.id,
            "fields": [
                {"key": "company_name", "label": "Company", "data_type": "string", "target_field_name": "partner_name", "active": True},
                {"key": "contact_firstname", "label": "Firstname", "data_type": "string", "target_field_name": "x_firstname", "active": True},
                {"key": "contact_lastname", "label": "Lastname", "data_type": "string", "target_field_name": "x_lastname", "active": True},
                {"key": "product_category", "label": "Product Category", "data_type": "list", "target_field_name": "x_product_category", "active": True},
                {"key": "products", "label": "Products", "data_type": "list", "target_field_name": "x_product_details", "active": True},
                {"key": "services", "label": "Services", "data_type": "list", "target_field_name": "x_product_details", "active": True},
                {"key": "whatsapp_url", "label": "WhatsApp", "data_type": "url", "target_field_name": "x_url_whatsapp_group", "active": True},
            ],
        }
        job.with_context(ai_crm_internal_write=True).write({"template_snapshot": custom_snap})

        mock_lead_fields = dict(self.env["crm.lead"]._fields)
        mock_lead_fields.update({
            "x_firstname": _MockField("char"),
            "x_lastname": _MockField("char"),
            "x_product_category": _MockField("char"),
            "x_product_details": _MockField("text"),
            "x_url_whatsapp_group": _MockField("char"),
        })
        crm_model = self.env["crm.lead"]
        with patch.object(type(crm_model), "_fields", new=mock_lead_fields):
            vals = CRMService(self.env).build_crm_lead_vals(job, {
                "company_name": "SGT Chem Co",
                "contact_firstname": "An",
                "contact_lastname": "Nguyen",
                "product_category": ["Resins", "Additives"],
                "products": ["Titanium Dioxide", "Carbon Black"],
                "services": ["Custom Mixing"],
                "whatsapp_url": "https://wa.me/84901234567",
            })

        self.assertEqual(vals["x_firstname"], "An")
        self.assertEqual(vals["x_lastname"], "Nguyen")
        self.assertEqual(vals["contact_name"], "An Nguyen")
        self.assertEqual(vals["x_product_category"], "Resins, Additives")
        self.assertIn("Products:\n- Titanium Dioxide\n- Carbon Black", vals["x_product_details"])
        self.assertIn("Services:\n- Custom Mixing", vals["x_product_details"])
        self.assertEqual(vals["x_url_whatsapp_group"], "https://wa.me/84901234567")

        # Verify WhatsApp & Zalo social links remain grounded in cleaned_content
        page = CrawlerService(rate_limit_delay=0).parse_html(
            "<html><body><footer><a href='https://wa.me/84901234567'></a><a href='https://zalo.me/12345'></a></footer></body></html>",
            "https://sgtchem.com/",
            {"sgtchem.com"},
            page_id=1,
            crawl_depth=0,
            http_status=200,
        )
        self.assertIn("https://wa.me/84901234567", page.contact_info["social_links"]["whatsapp"])
        self.assertIn("https://wa.me/84901234567", page.cleaned_content)
