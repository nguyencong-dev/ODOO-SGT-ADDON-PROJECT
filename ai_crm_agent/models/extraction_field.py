# -*- coding: utf-8 -*-
import json
from odoo import api, fields, models, _
from odoo.exceptions import ValidationError

from ..services.schema_service import (
    CRM_WRITABLE_FIELD_ALLOWLIST,
    SchemaService,
)


DATA_TYPE_SELECTION = [
    ("string", "String"),
    ("text", "Text"),
    ("integer", "Integer"),
    ("float", "Float"),
    ("boolean", "Boolean"),
    ("email", "Email"),
    ("phone", "Phone"),
    ("url", "URL"),
    ("list", "List"),
]

RESEARCH_PRIORITY_SELECTION = [
    ("high", "High"),
    ("normal", "Normal"),
    ("low", "Low"),
]


class AiExtractionField(models.Model):
    _name = "ai.extraction.field"
    _description = "AI Extraction Field"
    _order = "sequence, id"

    template_id = fields.Many2one(
        comodel_name="ai.extraction.template",
        string="Template",
        required=True,
        ondelete="cascade",
        index=True,
    )
    key = fields.Char(string="Field Key", required=True)
    label = fields.Char(string="Field Label", required=True)
    description = fields.Text(string="Description")
    data_type = fields.Selection(
        selection=DATA_TYPE_SELECTION,
        string="Data Type",
        required=True,
        default="string",
    )
    required = fields.Boolean(
        string="Required for Lead",
        default=False,
        help="Required before creating a CRM Lead. Does not force the LLM to fabricate missing data.",
    )
    research_priority = fields.Selection(
        selection=RESEARCH_PRIORITY_SELECTION,
        string="Research Priority",
        required=True,
        default="normal",
    )
    default_value = fields.Json(
        string="Default Value",
        help="Optional fallback suggestion metadata; never treated as extracted website evidence.",
    )
    validation_rule = fields.Json(
        string="Validation Rule",
        help="Declarative JSON rules (max_length, min_length, min, max, allowed_values, regex).",
    )
    validation_rule_text = fields.Text(
        string="Validation Rule (JSON)",
        compute="_compute_validation_rule_text",
        inverse="_inverse_validation_rule_text",
    )
    extraction_instruction = fields.Text(string="Extraction Instruction")
    target_field_id = fields.Many2one(
        comodel_name="ir.model.fields",
        string="CRM Target Field",
        ondelete="set null",
        domain=lambda self: [
            ("model", "=", "crm.lead"),
            ("name", "in", sorted(CRM_WRITABLE_FIELD_ALLOWLIST.keys())),
        ],
    )
    target_field_name = fields.Char(
        string="CRM Target Field Name",
        compute="_compute_target_field_name",
        store=True,
    )
    sequence = fields.Integer(string="Sequence", default=10)
    active = fields.Boolean(string="Active", default=True)

    _template_key_uniq = models.Constraint(
        "UNIQUE(template_id, key)",
        "Field key must be unique within the same Extraction Template.",
    )

    @api.depends("target_field_id", "target_field_id.name")
    def _compute_target_field_name(self):
        for rec in self:
            rec.target_field_name = rec.target_field_id.name if rec.target_field_id else False

    @api.depends("validation_rule")
    def _compute_validation_rule_text(self):
        for rec in self:
            if rec.validation_rule:
                rec.validation_rule_text = json.dumps(
                    rec.validation_rule, indent=2, ensure_ascii=False
                )
            else:
                rec.validation_rule_text = ""

    def _inverse_validation_rule_text(self):
        for rec in self:
            raw = (rec.validation_rule_text or "").strip()
            if not raw:
                rec.validation_rule = False
                continue
            try:
                parsed = json.loads(raw)
            except json.JSONDecodeError as exc:
                raise ValidationError(
                    _("Invalid JSON in Validation Rule: %s") % str(exc)
                ) from exc
            rec.validation_rule = parsed

    @api.constrains("key", "data_type", "validation_rule", "target_field_id")
    def _check_field_configuration(self):
        for rec in self:
            try:
                SchemaService.validate_field_key(rec.key)
                SchemaService.validate_data_type(rec.data_type)
                SchemaService.validate_validation_rule(rec.validation_rule, rec.data_type)
                target_name = rec.target_field_id.name if rec.target_field_id else None
                if rec.target_field_id and rec.target_field_id.model != "crm.lead":
                    raise ValueError("CRM Target Field must belong to crm.lead.")
                SchemaService.validate_crm_mapping(target_name, rec.data_type)
            except ValueError as exc:
                raise ValidationError(str(exc)) from exc

    def _to_spec_dict(self) -> dict:
        self.ensure_one()
        return {
            "key": self.key,
            "label": self.label,
            "description": self.description or "",
            "data_type": self.data_type,
            "required": bool(self.required),
            "research_priority": self.research_priority or "normal",
            "default_value": self.default_value,
            "validation_rule": self.validation_rule or {},
            "extraction_instruction": self.extraction_instruction or "",
            "target_field_name": self.target_field_name or None,
            "sequence": self.sequence,
            "active": bool(self.active),
        }
