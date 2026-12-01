# -*- coding: utf-8 -*-
import base64
from datetime import date, datetime, timedelta
import io
import json
from unittest.mock import patch

import openpyxl

from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import TransactionCase, tagged


@tagged("post_install", "-at_install")
class TestCrmPipelineExport(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env = cls.env(context=dict(cls.env.context, tz="Asia/Ho_Chi_Minh"))

        group_salesman = cls.env.ref("sales_team.group_sale_salesman")
        group_manager = cls.env.ref("sales_team.group_sale_manager")

        cls.salesman_user = cls.env["res.users"].create({
            "name": "Test Salesperson",
            "login": "test_salesperson_export@example.com",
            "email": "test_salesperson_export@example.com",
            "group_ids": [(6, 0, [group_salesman.id])],
        })
        cls.manager_user = cls.env["res.users"].create({
            "name": "Test Sales Manager",
            "login": "test_manager_export@example.com",
            "email": "test_manager_export@example.com",
            "group_ids": [(6, 0, [group_manager.id])],
        })
        cls.owner_two = cls.env["res.users"].create({
            "name": "Test Owner Two",
            "login": "test_owner_two_export@example.com",
            "email": "test_owner_two_export@example.com",
            "group_ids": [(6, 0, [group_salesman.id])],
        })

        cls.team_alpha = cls.env["crm.team"].create({"name": "Team Export Alpha"})
        cls.team_beta = cls.env["crm.team"].create({"name": "Team Export Beta"})

        cls.stage_new = cls.env["crm.stage"].create({"name": "Export New", "sequence": 1})
        cls.stage_prop = cls.env["crm.stage"].create({"name": "Export Proposition", "sequence": 2})
        cls.stage_won = cls.env["crm.stage"].create({"name": "Export Won", "sequence": 90, "is_won": True})

        cls.source_fb = cls.env["utm.source"].create({"name": "Export Facebook"})
        cls.source_event = cls.env["utm.source"].create({"name": "Export Event"})

        Lead = cls.env["crm.lead"]
        cls.has_x_event = "x_event" in Lead._fields

        vals_open = {
            "name": "Deal Alpha Open",
            "type": "opportunity",
            "team_id": cls.team_alpha.id,
            "stage_id": cls.stage_prop.id,
            "user_id": cls.salesman_user.id,
            "source_id": cls.source_fb.id,
            "expected_revenue": 15000000.0,
            "probability": 50.0,
        }
        vals_won = {
            "name": "Deal Beta Won",
            "type": "opportunity",
            "team_id": cls.team_beta.id,
            "stage_id": cls.stage_won.id,
            "user_id": cls.owner_two.id,
            "source_id": cls.source_event.id,
            "expected_revenue": 45000000.0,
            "probability": 100.0,
            "date_closed": datetime(2026, 10, 15, 10, 0, 0),
        }
        vals_formula = {
            "name": "=1+1 Formula Safe Deal",
            "type": "opportunity",
            "team_id": cls.team_alpha.id,
            "stage_id": cls.stage_new.id,
            "user_id": cls.salesman_user.id,
            "source_id": cls.source_event.id,
            "expected_revenue": 10000000.0,
            "probability": 10.0,
        }
        vals_lost = {
            "name": "Deal Alpha Lost",
            "type": "opportunity",
            "team_id": cls.team_alpha.id,
            "stage_id": cls.stage_new.id,
            "user_id": cls.salesman_user.id,
            "source_id": cls.source_fb.id,
            "expected_revenue": 25000000.0,
            "probability": 0.0,
            "active": False,
            "date_closed": datetime(2026, 10, 20, 8, 0, 0),
        }

        if cls.has_x_event:
            vals_won["x_event"] = "Vietnam Expo 2026"
            vals_formula["x_event"] = "Tech Summit 2026"

        # Prevent sgt_deal_sync from firing external XML-RPC calls during unit tests
        with patch.object(type(Lead), "_sync_deal_to_odoo2", return_value=None, create=True):
            cls.lead_open = Lead.create(vals_open)
            cls.lead_won = Lead.create(vals_won)
            cls.lead_formula = Lead.create(vals_formula)
            cls.lead_lost = Lead.create(vals_lost)
        cls.all_test_ids = [cls.lead_open.id, cls.lead_won.id, cls.lead_formula.id, cls.lead_lost.id]

    def _create_manager_wizard(self, vals=None, ctx=None):
        Wizard = self.env["sgt.crm.pipeline.export.wizard"].with_user(self.manager_user)
        if ctx:
            Wizard = Wizard.with_context(**ctx)
        return Wizard.create(vals or {})

    def test_01_access_control_sales_manager_only(self):
        with self.assertRaises(AccessError):
            self.env["sgt.crm.pipeline.export.wizard"].with_user(self.salesman_user).create({})
        with self.assertRaises(AccessError):
            self.env["sgt.crm.pipeline.export.service"].with_user(self.salesman_user).generate_pipeline_xlsx(
                self.lead_open
            )
        wiz = self._create_manager_wizard({"team_ids": [(6, 0, [self.team_alpha.id])]})
        self.assertTrue(wiz.exists())

    def test_02_wizard_filters_and_validation(self):
        # Invalid date order
        with self.assertRaises(ValidationError):
            self._create_manager_wizard({
                "date_from": date(2026, 11, 10),
                "date_to": date(2026, 11, 1),
            })

        # Filter by team + active status
        wiz_team = self._create_manager_wizard({
            "filter_scope": "current",
            "active_domain_json": json.dumps([("id", "in", self.all_test_ids)]),
            "team_ids": [(6, 0, [self.team_alpha.id])],
            "pipeline_status": "active",
        })
        self.assertEqual(wiz_team.matched_count, 2)
        self.assertEqual(wiz_team.matched_revenue, 25000000.0)

        # Filter by stage
        wiz_stage = self._create_manager_wizard({
            "filter_scope": "current",
            "active_domain_json": json.dumps([("id", "in", self.all_test_ids)]),
            "stage_ids": [(6, 0, [self.stage_won.id])],
            "pipeline_status": "all",
        })
        self.assertEqual(wiz_stage.matched_count, 1)
        self.assertEqual(wiz_stage.matched_revenue, 45000000.0)

        # Filter by lost status
        wiz_lost = self._create_manager_wizard({
            "filter_scope": "current",
            "active_domain_json": json.dumps([("id", "in", self.all_test_ids)]),
            "pipeline_status": "lost",
        })
        self.assertEqual(wiz_lost.matched_count, 1)
        self.assertEqual(wiz_lost.matched_revenue, 25000000.0)

        # Filter by closed date range
        wiz_closed = self._create_manager_wizard({
            "filter_scope": "current",
            "active_domain_json": json.dumps([("id", "in", self.all_test_ids)]),
            "date_filter_type": "date_closed",
            "date_from": date(2026, 10, 14),
            "date_to": date(2026, 10, 16),
            "pipeline_status": "all",
        })
        self.assertEqual(wiz_closed.matched_count, 1)
        self.assertEqual(wiz_closed.matched_revenue, 45000000.0)

        # Filter by event keyword when x_event exists
        if self.has_x_event:
            wiz_event = self._create_manager_wizard({
                "filter_scope": "current",
                "active_domain_json": json.dumps([("id", "in", self.all_test_ids)]),
                "event_keyword": "Vietnam Expo",
                "pipeline_status": "all",
            })
            self.assertEqual(wiz_event.matched_count, 1)

    def test_03_active_domain_and_selection_context(self):
        # Context from List Action binding
        wiz_sel = self._create_manager_wizard(
            ctx={
                "active_model": "crm.lead",
                "active_ids": [self.lead_open.id, self.lead_lost.id],
            }
        )
        self.assertEqual(wiz_sel.filter_scope, "selected")
        self.assertEqual(wiz_sel.matched_count, 2)
        self.assertEqual(wiz_sel.matched_revenue, 40000000.0)

        # Unsafe domain field blocked
        wiz_bad = self._create_manager_wizard({
            "filter_scope": "current",
            "active_domain_json": json.dumps([["_private", "=", 1]]),
        })
        with self.assertRaises(UserError):
            wiz_bad._find_matching_leads()

    def test_04_xlsx_structure_formulas_totals_and_charts(self):
        wiz = self._create_manager_wizard({
            "filter_scope": "current",
            "active_domain_json": json.dumps([("id", "in", self.all_test_ids)]),
            "pipeline_status": "all",
            "include_summary_sheet": True,
        })
        action = wiz.action_export_xlsx()
        self.assertEqual(action["type"], "ir.actions.act_url")
        self.assertIn("/web/content/", action["url"])
        self.assertIn("download=true", action["url"])
        self.assertTrue(wiz.file_data)
        self.assertTrue(wiz.file_name.endswith(".xlsx"))

        raw_bytes = base64.b64decode(wiz.file_data)
        wb_formulas = openpyxl.load_workbook(io.BytesIO(raw_bytes), data_only=False)
        wb_values = openpyxl.load_workbook(io.BytesIO(raw_bytes), data_only=True)

        self.assertEqual(wb_formulas.sheetnames, ["Summary", "Pipeline Detail"])

        # Inspect Pipeline Detail
        detail_f = wb_formulas["Pipeline Detail"]
        detail_v = wb_values["Pipeline Detail"]

        headers = [detail_f.cell(4, col).value for col in range(1, 12)]
        self.assertEqual(
            headers,
            ["#", "Deal", "Stage", "Status", "Owner", "Sales Team", "Amount", "Source", "Event", "Create Date", "Close Date"],
        )

        # Verify formula injection neutralization on Deal starting with '='
        deal_names_types = [
            (detail_f.cell(r, 2).value, detail_f.cell(r, 2).data_type)
            for r in range(5, 9)
        ]
        formula_deal = [item for item in deal_names_types if item[0] == "=1+1 Formula Safe Deal"]
        self.assertEqual(len(formula_deal), 1)
        self.assertEqual(formula_deal[0][1], "s")

        # Verify Total row at row 9 (4 deals -> rows 5..8, total at row 9)
        self.assertEqual(detail_f.cell(9, 1).value, "TOTAL")
        self.assertEqual(detail_f.cell(9, 2).value, "=COUNTA(B5:B8)")
        self.assertEqual(detail_v.cell(9, 2).value, 4)
        self.assertEqual(detail_f.cell(9, 7).value, "=SUM(G5:G8)")
        self.assertEqual(detail_v.cell(9, 7).value, 95000000.0)

        # Inspect Summary sheet KPIs and Charts
        summary_f = wb_formulas["Summary"]
        summary_v = wb_values["Summary"]

        self.assertEqual(summary_f["A6"].value, "=COUNTA('Pipeline Detail'!B5:B8)")
        self.assertEqual(summary_v["A6"].value, 4)
        self.assertEqual(summary_v["B6"].value, 2)  # Open
        self.assertEqual(summary_v["C6"].value, 1)  # Won
        self.assertEqual(summary_v["D6"].value, 1)  # Lost
        self.assertEqual(summary_v["A8"].value, 95000000.0)
        self.assertEqual(summary_v["C8"].value, 45000000.0)

        self.assertEqual(len(summary_f._charts), 3)

    def test_05_empty_result_and_detail_only_mode(self):
        wiz = self._create_manager_wizard({
            "filter_scope": "current",
            "active_domain_json": json.dumps([("id", "=", -1)]),
            "include_summary_sheet": False,
        })
        self.assertEqual(wiz.matched_count, 0)
        wiz.action_export_xlsx()

        raw_bytes = base64.b64decode(wiz.file_data)
        wb = openpyxl.load_workbook(io.BytesIO(raw_bytes), data_only=True)
        self.assertEqual(wb.sheetnames, ["Pipeline Detail"])
        detail = wb["Pipeline Detail"]
        self.assertEqual(detail.cell(6, 1).value, "TOTAL")
        self.assertEqual(detail.cell(6, 2).value, 0)
        self.assertEqual(detail.cell(6, 7).value, 0)
