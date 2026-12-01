# -*- coding: utf-8 -*-
import base64
from datetime import datetime, time, timedelta
import json

from dateutil.relativedelta import relativedelta
import pytz

from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError


class CrmPipelineExportWizard(models.TransientModel):
    _name = "sgt.crm.pipeline.export.wizard"
    _description = "Export CRM Pipeline to Excel Wizard"

    filter_scope = fields.Selection(
        [
            ("current", "Current Pipeline Filter"),
            ("selected", "Selected Deals Only"),
            ("custom", "Custom Wizard Filters"),
        ],
        string="Filter Scope",
        default="custom",
        required=True,
    )
    active_domain_json = fields.Text(string="Active Pipeline Domain", default="[]")
    selected_ids_json = fields.Text(string="Selected Deal IDs", default="[]")
    active_test_false = fields.Boolean(string="Include Inactive From Context", default=False)
    search_summary = fields.Char(string="Active Pipeline Filters", readonly=True)
    has_pipeline_context = fields.Boolean(compute="_compute_has_pipeline_context")
    has_selected_ids = fields.Boolean(compute="_compute_has_pipeline_context")

    period_preset = fields.Selection(
        [
            ("all", "All Time"),
            ("this_month", "This Month"),
            ("last_month", "Last Month"),
            ("this_quarter", "This Quarter"),
            ("this_year", "This Year"),
            ("custom", "Custom Date Range"),
        ],
        string="Time Period",
        default="all",
        required=True,
    )
    date_filter_type = fields.Selection(
        [
            ("create_date", "Created Date"),
            ("date_closed", "Closed Date"),
        ],
        string="Date Field",
        default="create_date",
        required=True,
    )
    date_from = fields.Date(string="From Date")
    date_to = fields.Date(string="To Date")

    team_ids = fields.Many2many("crm.team", string="Sales Teams")
    stage_ids = fields.Many2many("crm.stage", string="Stages")
    user_ids = fields.Many2many(
        "res.users",
        string="Owners (Salespersons)",
        domain="[('share', '=', False)]",
    )
    source_ids = fields.Many2many("utm.source", string="Sources")
    event_keyword = fields.Char(
        string="Event Contains",
        help="Filter deals whose Event name contains this keyword.",
    )
    pipeline_status = fields.Selection(
        [
            ("from_view", "As Filtered in Pipeline"),
            ("active", "Active Pipeline (Open & Won)"),
            ("open", "Open Only"),
            ("won", "Won Only"),
            ("lost", "Lost / Archived Only"),
            ("all", "All Deals (Open, Won & Lost)"),
        ],
        string="Deal Status",
        default="active",
        required=True,
    )
    lead_type = fields.Selection(
        [
            ("opportunity", "Opportunities (Pipeline)"),
            ("all", "Leads & Opportunities"),
        ],
        string="Record Type",
        default="opportunity",
        required=True,
    )
    include_summary_sheet = fields.Boolean(
        string="Include Summary Sheet & Charts",
        default=True,
    )

    currency_id = fields.Many2one(
        "res.currency",
        default=lambda self: self.env.company.currency_id,
        readonly=True,
    )
    matched_count = fields.Integer(
        string="Matching Deals",
        compute="_compute_preview_stats",
    )
    matched_revenue = fields.Monetary(
        string="Total Pipeline Amount",
        currency_field="currency_id",
        compute="_compute_preview_stats",
    )
    preview_warning = fields.Char(compute="_compute_preview_stats")

    file_data = fields.Binary(string="Generated Excel File", readonly=True, attachment=False)
    file_name = fields.Char(string="Filename", readonly=True)

    @api.model
    def default_get(self, fields_list):
        res = super().default_get(fields_list)
        ctx = self.env.context
        if "default_active_domain_json" not in ctx and ctx.get("active_model") == "crm.lead":
            active_domain = ctx.get("active_domain")
            active_ids = ctx.get("active_ids") or []
            if active_domain:
                res["active_domain_json"] = json.dumps(active_domain)
                res["filter_scope"] = "current"
                res["pipeline_status"] = "from_view"
                res["search_summary"] = _("Captured active CRM list filter")
            elif active_ids:
                res["selected_ids_json"] = json.dumps(active_ids)
                res["filter_scope"] = "selected"
                res["pipeline_status"] = "from_view"
                res["search_summary"] = _("%d selected record(s)") % len(active_ids)
            if ctx.get("active_test") is False:
                res["active_test_false"] = True
        return res

    @api.depends("active_domain_json", "selected_ids_json")
    def _compute_has_pipeline_context(self):
        for wiz in self:
            has_domain = bool(wiz.active_domain_json and wiz.active_domain_json.strip() not in ("", "[]"))
            has_ids = bool(self._parse_json_id_list(wiz.selected_ids_json))
            wiz.has_selected_ids = has_ids
            wiz.has_pipeline_context = has_domain or has_ids

    @api.onchange("period_preset")
    def _onchange_period_preset(self):
        today = fields.Date.context_today(self)
        if self.period_preset == "all":
            self.date_from = False
            self.date_to = False
        elif self.period_preset == "this_month":
            self.date_from = today.replace(day=1)
            self.date_to = today
        elif self.period_preset == "last_month":
            first_this = today.replace(day=1)
            last_prev = first_this - timedelta(days=1)
            self.date_from = last_prev.replace(day=1)
            self.date_to = last_prev
        elif self.period_preset == "this_quarter":
            q_month = ((today.month - 1) // 3) * 3 + 1
            self.date_from = today.replace(month=q_month, day=1)
            self.date_to = today
        elif self.period_preset == "this_year":
            self.date_from = today.replace(month=1, day=1)
            self.date_to = today

    @api.onchange("date_from", "date_to")
    def _onchange_dates(self):
        if (self.date_from or self.date_to) and self.period_preset == "all":
            self.period_preset = "custom"

    @api.onchange("filter_scope")
    def _onchange_filter_scope(self):
        if self.filter_scope == "custom" and self.pipeline_status == "from_view":
            self.pipeline_status = "active"
        elif self.filter_scope in ("current", "selected") and self.pipeline_status == "active":
            self.pipeline_status = "from_view"

    @api.constrains("date_from", "date_to")
    def _check_dates(self):
        for wiz in self:
            if wiz.date_from and wiz.date_to and wiz.date_from > wiz.date_to:
                raise ValidationError(_("From Date cannot be later than To Date."))

    @staticmethod
    def _parse_json_id_list(raw_json):
        if not raw_json:
            return []
        try:
            data = json.loads(raw_json)
        except (TypeError, ValueError):
            return []
        if not isinstance(data, list):
            return []
        return [int(item) for item in data if isinstance(item, int) and not isinstance(item, bool)]

    def _parse_active_domain(self, raw_json):
        if not raw_json:
            return []
        try:
            data = json.loads(raw_json)
        except (TypeError, ValueError):
            raise UserError(self.env._("Invalid active pipeline filter format."))
        if not isinstance(data, list):
            raise UserError(self.env._("Invalid active pipeline filter format."))

        parsed = []
        for item in data:
            if item in ("&", "|", "!"):
                parsed.append(item)
            elif isinstance(item, (list, tuple)) and len(item) == 3:
                left, op, right = item
                if left in (0, 1) and op == "=" and right == 1:
                    parsed.append((left, op, right))
                elif isinstance(left, str) and isinstance(op, str):
                    if left.startswith("_") or "._" in left:
                        raise UserError(self.env._("Unsupported field in pipeline filter: %s", left))
                    parsed.append((left, op, right))
                else:
                    raise UserError(self.env._("Unsupported filter expression in pipeline domain."))
            else:
                raise UserError(self.env._("Unsupported filter expression in pipeline domain."))
        return parsed

    def _utc_bounds(self, start_date, end_date):
        service = self.env["sgt.crm.pipeline.export.service"]
        user_tz = service._get_user_timezone()
        lower = None
        upper = None
        if start_date:
            local_start = user_tz.localize(datetime.combine(start_date, time.min))
            lower = fields.Datetime.to_string(local_start.astimezone(pytz.UTC).replace(tzinfo=None))
        if end_date:
            local_stop = user_tz.localize(datetime.combine(end_date + timedelta(days=1), time.min))
            upper = fields.Datetime.to_string(local_stop.astimezone(pytz.UTC).replace(tzinfo=None))
        return lower, upper

    def _build_domain_and_context(self):
        self.ensure_one()
        Lead = self.env["crm.lead"]
        domain = []
        include_inactive = False

        if self.filter_scope == "selected":
            selected_ids = self._parse_json_id_list(self.selected_ids_json)
            if not selected_ids:
                raise UserError(_("No records were selected for export."))
            domain.append(("id", "in", selected_ids))
            include_inactive = True
        elif self.filter_scope == "current":
            domain.extend(self._parse_active_domain(self.active_domain_json))
            if self.active_test_false:
                include_inactive = True
        else:
            if self.lead_type == "opportunity":
                domain.append(("type", "=", "opportunity"))

        if self.date_from and self.date_to and self.date_from > self.date_to:
            raise ValidationError(_("From Date cannot be later than To Date."))

        if self.date_from or self.date_to:
            lower, upper = self._utc_bounds(self.date_from, self.date_to)
            if lower:
                domain.append((self.date_filter_type, ">=", lower))
            if upper:
                domain.append((self.date_filter_type, "<", upper))

        if self.team_ids:
            domain.append(("team_id", "in", self.team_ids.ids))
        if self.stage_ids:
            domain.append(("stage_id", "in", self.stage_ids.ids))
        if self.user_ids:
            domain.append(("user_id", "in", self.user_ids.ids))
        if self.source_ids:
            domain.append(("source_id", "in", self.source_ids.ids))

        event_kw = (self.event_keyword or "").strip()
        if event_kw:
            has_x_event = "x_event" in Lead._fields
            has_lost_event = "lost_event" in Lead._fields
            if has_x_event and has_lost_event:
                domain.extend(["|", ("x_event", "ilike", event_kw), ("lost_event", "ilike", event_kw)])
            elif has_x_event:
                domain.append(("x_event", "ilike", event_kw))
            elif has_lost_event:
                domain.append(("lost_event", "ilike", event_kw))

        if self.pipeline_status == "active":
            domain.append(("active", "=", True))
        elif self.pipeline_status == "open":
            domain.extend([("active", "=", True), ("won_status", "=", "pending")])
        elif self.pipeline_status == "won":
            domain.append(("won_status", "=", "won"))
        elif self.pipeline_status == "lost":
            domain.append(("won_status", "=", "lost"))
            include_inactive = True
        elif self.pipeline_status == "all":
            include_inactive = True

        return domain, include_inactive

    def _find_matching_leads(self):
        self.ensure_one()
        domain, include_inactive = self._build_domain_and_context()
        Lead = self.env["crm.lead"]
        if include_inactive:
            Lead = Lead.with_context(active_test=False)
        return Lead.search(domain, order="create_date desc, id desc")

    def _build_filter_summary(self):
        self.ensure_one()
        parts = []
        if self.filter_scope == "current":
            parts.append(f"Pipeline Filter ({self.search_summary or 'Active View'})")
        elif self.filter_scope == "selected":
            count = len(self._parse_json_id_list(self.selected_ids_json))
            parts.append(f"Selected Deals ({count})")

        if self.date_from or self.date_to:
            d_label = "Created" if self.date_filter_type == "create_date" else "Closed"
            d_from = self.date_from.strftime("%Y-%m-%d") if self.date_from else "..."
            d_to = self.date_to.strftime("%Y-%m-%d") if self.date_to else "..."
            parts.append(f"{d_label}: {d_from} to {d_to}")

        if self.team_ids:
            parts.append("Teams: " + ", ".join(self.team_ids.mapped("name")))
        if self.stage_ids:
            parts.append("Stages: " + ", ".join(self.stage_ids.mapped("name")))
        if self.user_ids:
            parts.append("Owners: " + ", ".join(self.user_ids.mapped("name")))
        if self.source_ids:
            parts.append("Sources: " + ", ".join(self.source_ids.mapped("name")))
        if self.event_keyword and self.event_keyword.strip():
            parts.append(f"Event ~ '{self.event_keyword.strip()}'")

        status_map = dict(self._fields["pipeline_status"].selection)
        if self.pipeline_status != "from_view":
            parts.append(f"Status: {status_map.get(self.pipeline_status, self.pipeline_status)}")

        return " | ".join(parts) if parts else "All Active Pipeline Opportunities"

    @api.depends(
        "filter_scope",
        "active_domain_json",
        "selected_ids_json",
        "active_test_false",
        "date_filter_type",
        "date_from",
        "date_to",
        "team_ids",
        "stage_ids",
        "user_ids",
        "source_ids",
        "event_keyword",
        "pipeline_status",
        "lead_type",
    )
    def _compute_preview_stats(self):
        for wiz in self:
            wiz.preview_warning = False
            if wiz.date_from and wiz.date_to and wiz.date_from > wiz.date_to:
                wiz.matched_count = 0
                wiz.matched_revenue = 0.0
                wiz.preview_warning = _("From Date cannot be later than To Date.")
                continue
            try:
                leads = wiz._find_matching_leads()
            except (UserError, ValidationError) as exc:
                wiz.matched_count = 0
                wiz.matched_revenue = 0.0
                wiz.preview_warning = str(exc)
                continue
            wiz.matched_count = len(leads)
            wiz.matched_revenue = sum(leads.mapped("expected_revenue"))
            if not leads:
                wiz.preview_warning = _("No CRM pipeline deals match the selected filters.")

    def action_export_xlsx(self):
        self.ensure_one()
        service = self.env["sgt.crm.pipeline.export.service"]
        service._check_manager_access()

        leads = self._find_matching_leads()
        filter_summary = self._build_filter_summary()
        xlsx_bytes = service.generate_pipeline_xlsx(
            leads,
            filter_summary=filter_summary,
            include_summary=self.include_summary_sheet,
            currency=self.env.company.currency_id,
        )

        user_tz = service._get_user_timezone()
        stamp = datetime.now(pytz.UTC).astimezone(user_tz).strftime("%Y%m%d_%H%M%S")
        filename = f"CRM_Pipeline_Export_{stamp}.xlsx"

        self.write({
            "file_data": base64.b64encode(xlsx_bytes),
            "file_name": filename,
        })

        return {
            "type": "ir.actions.act_url",
            "url": (
                f"/web/content/?model={self._name}&id={self.id}"
                f"&field=file_data&filename_field=file_name&download=true"
            ),
            "target": "self",
        }
