# -*- coding: utf-8 -*-
from unittest.mock import patch

from odoo.tests.common import TransactionCase, tagged


@tagged("post_install", "-at_install", "ai_crm_agent")
class TestDuplicateDetection(TransactionCase):
    def setUp(self):
        super().setUp()
        self.crm_user = self.env["res.users"].with_context(no_reset_password=True).create({
            "name": "Dup Checker Sales",
            "login": "dup_sales_test",
            "email": "dupcheck@company.test",
            "group_ids": [(6, 0, [
                self.env.ref("sales_team.group_sale_salesman").id,
                self.env.ref("ai_crm_agent.group_ai_crm_user").id,
            ])],
        })
        self.tpl = self.env.ref("ai_crm_agent.template_general_company")
        self.existing_lead = self.env["crm.lead"].create({
            "name": "Existing Alpha Lead",
            "type": "lead",
            "partner_name": "Alpha Manufacturing Co., Ltd",
            "website": "https://www.alphamfg.com",
            "email_from": "contact@alphamfg.com",
            "phone": "+84 28 3999 7777",
            "user_id": self.crm_user.id,
        })

    def test_detects_domain_email_phone_name_and_blocks_accidental_create(self):
        Job = self.env["ai.extraction.job"].with_user(self.crm_user)
        with patch("odoo.addons.ai_crm_agent.models.extraction_job.validate_and_pin_url", return_value=("alphamfg.com", "93.184.216.34")):
            started = Job.action_start("https://alphamfg.com", self.tpl.id)
        job = Job.browse(started["job_id"])
        job.with_context(ai_crm_internal_write=True).write({
            "state": "reviewing",
            "extracted_data": {
                "company_name": "Alpha Manufacturing JSC",
                "website": "https://alphamfg.com/",
                "email": "contact@alphamfg.com",
                "phone": "02839997777",
            },
        })

        # Without force_create=True, duplicate warning is returned and no duplicate Lead is created
        res = job.action_create_lead(force_create=False)
        self.assertFalse(res["created"])
        self.assertTrue(res.get("duplicate_warning"))
        self.assertTrue(res["duplicate_result"]["strong_duplicate"])
        self.assertEqual(res["duplicate_result"]["matches"][0]["lead_id"], self.existing_lead.id)
        self.assertEqual(job.state, "reviewing")

        # User explicitly confirms force_create=True
        forced = job.action_create_lead(force_create=True)
        self.assertTrue(forced["created"])
        self.assertEqual(job.state, "completed")

    def test_generic_gmail_is_low_confidence_not_strong_duplicate(self):
        gmail_lead = self.env["crm.lead"].create({
            "name": "Other Business",
            "type": "lead",
            "partner_name": "Unrelated Bakery",
            "email_from": "info@gmail.com",
            "user_id": self.crm_user.id,
        })
        Job = self.env["ai.extraction.job"].with_user(self.crm_user)
        with patch("odoo.addons.ai_crm_agent.models.extraction_job.validate_and_pin_url", return_value=("freshcorp.com", "93.184.216.34")):
            started = Job.action_start("https://freshcorp.com", self.tpl.id)
        job = Job.browse(started["job_id"])
        job.with_context(ai_crm_internal_write=True).write({
            "state": "reviewing",
            "extracted_data": {
                "company_name": "FreshCorp Engineering",
                "website": "https://freshcorp.com/",
                "email": "info@gmail.com",
            },
        })

        dup = job._compute_duplicate_result(job.extracted_data)
        self.assertTrue(dup["has_duplicates"])
        self.assertFalse(dup["strong_duplicate"])
        match = next(m for m in dup["matches"] if m["lead_id"] == gmail_lead.id)
        self.assertEqual(match["confidence"], "low")
