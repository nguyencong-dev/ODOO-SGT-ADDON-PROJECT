# -*- coding: utf-8 -*-
import json
from odoo import api, fields, models, _
from odoo.exceptions import ValidationError

from ..services.schema_service import SchemaService


class AiExtractionTemplate(models.Model):
    _name = "ai.extraction.template"
    _description = "AI Extraction Template"
    _order = "name, id"

    name = fields.Char(string="Template Name", required=True)
    code = fields.Char(string="Template Code", required=True, copy=False, index=True)
    description = fields.Text(string="Description")
    field_ids = fields.One2many(
        comodel_name="ai.extraction.field",
        inverse_name="template_id",
        string="Extraction Fields",
        copy=True,
    )
    company_id = fields.Many2one(
        comodel_name="res.company",
        string="Company",
        default=lambda self: self.env.company,
        index=True,
    )
    active = fields.Boolean(string="Active", default=True)
    field_count = fields.Integer(
        string="Field Count",
        compute="_compute_field_count",
    )
    json_schema_preview = fields.Text(
        string="JSON Schema Preview",
        compute="_compute_json_schema_preview",
    )

    _code_company_uniq = models.Constraint(
        "UNIQUE(code, company_id)",
        "Template code must be unique per company.",
    )

    @api.depends("field_ids", "field_ids.active")
    def _compute_field_count(self):
        for template in self:
            template.field_count = len(template.field_ids.filtered("active"))

    @api.depends(
        "field_ids.key",
        "field_ids.label",
        "field_ids.description",
        "field_ids.data_type",
        "field_ids.required",
        "field_ids.research_priority",
        "field_ids.validation_rule",
        "field_ids.extraction_instruction",
        "field_ids.target_field_name",
        "field_ids.sequence",
        "field_ids.active",
    )
    def _compute_json_schema_preview(self):
        for template in self:
            try:
                schema = SchemaService.generate_json_schema(template._export_fields_spec())
                template.json_schema_preview = json.dumps(schema, indent=2, ensure_ascii=False)
            except ValueError as exc:
                template.json_schema_preview = f"Schema Error: {exc}"

    @api.constrains("code")
    def _check_code(self):
        for template in self:
            if not template.code or not template.code.strip():
                raise ValidationError(_("Template code cannot be empty."))

    def copy_data(self, default=None):
        default = dict(default or {})
        vals_list = super().copy_data(default=default)
        for template, vals in zip(self, vals_list):
            if "name" not in default:
                vals["name"] = _("%s (Copy)") % template.name
            if "code" not in default:
                base_code = f"{template.code}_copy"
                candidate = base_code
                idx = 1
                while self.with_context(active_test=False).search_count([
                    ("code", "=", candidate),
                    ("company_id", "=", template.company_id.id),
                ]):
                    idx += 1
                    candidate = f"{base_code}_{idx}"
                vals["code"] = candidate
        return vals_list

    def _export_fields_spec(self, active_only: bool = True) -> list[dict]:
        self.ensure_one()
        records = self.field_ids.sorted(key=lambda f: (f.sequence, f.id))
        if active_only:
            records = records.filtered("active")
        return [field._to_spec_dict() for field in records]

    def get_snapshot(self) -> dict:
        """Return an immutable JSON-serializable snapshot of this template and active fields."""
        self.ensure_one()
        fields_spec = self._export_fields_spec(active_only=True)
        SchemaService.validate_template_fields(fields_spec)
        return {
            "template_id": self.id,
            "name": self.name,
            "code": self.code,
            "description": self.description or "",
            "company_id": self.company_id.id if self.company_id else False,
            "fields": fields_spec,
        }

    def action_duplicate_template(self):
        self.ensure_one()
        new_template = self.copy()
        return {
            "type": "ir.actions.act_window",
            "res_model": "ai.extraction.template",
            "view_mode": "form",
            "res_id": new_template.id,
            "target": "current",
        }
