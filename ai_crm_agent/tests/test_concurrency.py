# -*- coding: utf-8 -*-
from unittest.mock import patch

from psycopg2 import IntegrityError

from odoo.exceptions import UserError
from odoo.tests.common import TransactionCase, tagged


@tagged("post_install", "-at_install", "ai_crm_agent")
class TestConcurrency(TransactionCase):
    def setUp(self):
        super().setUp()
        self.crm_user = self.env["res.users"].with_context(no_reset_password=True).create({
            "name": "Concurrent Tester",
            "login": "concurrent_crm_test",
            "email": "conc@company.test",
            "group_ids": [(6, 0, [
                self.env.ref("sales_team.group_sale_salesman").id,
                self.env.ref("ai_crm_agent.group_ai_crm_user").id,
            ])],
        })
        self.tpl = self.env.ref("ai_crm_agent.template_general_company")

    def test_idempotent_repeated_create_lead_calls_return_same_lead(self):
        Job = self.env["ai.extraction.job"].with_user(self.crm_user)
        with patch("odoo.addons.ai_crm_agent.models.extraction_job.validate_and_pin_url", return_value=("idempotent.com", "93.184.216.34")):
            started = Job.action_start("https://idempotent.com", self.tpl.id)
        job = Job.browse(started["job_id"])
        job.with_context(ai_crm_internal_write=True).write({
            "state": "reviewing",
            "extracted_data": {"company_name": "Idempotent Ltd", "website": "https://idempotent.com/"},
        })

        first = job.action_create_lead()
        second = job.action_create_lead()
        self.assertTrue(first["created"])
        self.assertFalse(second["created"])
        self.assertTrue(second.get("already_exists"))
        self.assertEqual(first["lead_id"], second["lead_id"])
        self.assertEqual(
            self.env["crm.lead"].search_count([("ai_extraction_job_id", "=", job.id)]),
            1,
        )

    def test_unique_db_constraint_and_cancelled_job_cannot_create_lead(self):
        Job = self.env["ai.extraction.job"].with_user(self.crm_user)
        with patch("odoo.addons.ai_crm_agent.models.extraction_job.validate_and_pin_url", return_value=("uniqtest.com", "93.184.216.34")):
            started = Job.action_start("https://uniqtest.com", self.tpl.id)
        job = Job.browse(started["job_id"])
        self.env["crm.lead"].create({
            "name": "Website Lead - First",
            "type": "lead",
            "ai_extraction_job_id": job.id,
        })
        with self.assertRaises(IntegrityError):
            with self.env.cr.savepoint():
                self.env["crm.lead"].create({
                    "name": "Website Lead - Duplicate",
                    "type": "lead",
                    "ai_extraction_job_id": job.id,
                })

        # Cancelled job cannot create a CRM Lead
        with patch("odoo.addons.ai_crm_agent.models.extraction_job.validate_and_pin_url", return_value=("cancelled.com", "93.184.216.34")):
            s2 = Job.action_start("https://cancelled.com", self.tpl.id)
        job2 = Job.browse(s2["job_id"])
        job2.action_cancel()
        with self.assertRaises(UserError):
            job2.action_create_lead()
