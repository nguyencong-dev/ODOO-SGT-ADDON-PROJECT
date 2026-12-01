# -*- coding: utf-8 -*-
import difflib
import logging
from typing import Any, Dict, List, Optional

from psycopg2 import IntegrityError

from odoo import fields, _
from odoo.exceptions import AccessError, UserError, ValidationError

from ..exceptions.extraction_exceptions import AICRMError, ErrorCode
from ..services.schema_service import CRM_WRITABLE_FIELD_ALLOWLIST
from ..services.validation_service import ValidationService
from ..utils.data_utils import (
    company_name_match_key,
    normalize_email,
    phone_digits,
)
from ..utils.text_utils import escape_html_text
from ..utils.url_utils import extract_domain, normalize_url

_logger = logging.getLogger(__name__)

# Free/shared email & website hosting domains cannot uniquely identify an enterprise
GENERIC_EMAIL_DOMAINS = frozenset({
    "gmail.com",
    "googlemail.com",
    "yahoo.com",
    "yahoo.com.vn",
    "outlook.com",
    "hotmail.com",
    "live.com",
    "msn.com",
    "icloud.com",
    "me.com",
    "aol.com",
    "proton.me",
    "protonmail.com",
    "zoho.com",
    "yandex.com",
    "mail.com",
    "gmx.com",
})

GENERIC_HOSTING_DOMAINS = frozenset({
    "facebook.com",
    "linkedin.com",
    "instagram.com",
    "wixsite.com",
    "wordpress.com",
    "blogspot.com",
    "sites.google.com",
    "github.io",
})


class CRMService:
    """Handles allowlisted CRM field mapping, scoped duplicate detection, and idempotent Lead creation."""

    def __init__(self, env):
        self.env = env

    def _resolve_country_id(self, country_text: str) -> int | bool:
        if not country_text:
            return False
        term = country_text.strip()
        Country = self.env["res.country"]
        rec = Country.search([("code", "=ilike", term)], limit=1)
        if not rec:
            rec = Country.search([("name", "=ilike", term)], limit=1)
        if not rec:
            rec = Country.search([("name", "ilike", term)], limit=1)
        return rec.id if rec else False

    def _resolve_state_id(self, state_text: str, country_id: int | bool = False) -> int | bool:
        if not state_text:
            return False
        term = state_text.strip()
        State = self.env["res.country.state"]
        domain: List[Any] = [("country_id", "=", country_id)] if country_id else []
        rec = State.search(domain + [("code", "=ilike", term)], limit=1)
        if not rec:
            rec = State.search(domain + [("name", "=ilike", term)], limit=1)
        if not rec:
            rec = State.search(domain + [("name", "ilike", term)], limit=1)
        return rec.id if rec else False

    @staticmethod
    def _format_html_description(value: Any, heading: Optional[str] = None) -> str:
        prefix = f"<p><strong>{escape_html_text(heading)}:</strong></p>" if heading else ""
        if isinstance(value, list):
            items = "".join(f"<li>{escape_html_text(item)}</li>" for item in value if item)
            return f"{prefix}<ul>{items}</ul>" if items else ""
        text = escape_html_text(value)
        paragraphs = [f"<p>{line}</p>" for line in text.splitlines() if line.strip()]
        body = "".join(paragraphs)
        return f"{prefix}{body}" if body else ""

    @staticmethod
    def _format_text_detail(value: Any, heading: Optional[str] = None) -> str:
        if isinstance(value, list):
            items = [f"- {str(item).strip()}" for item in value if str(item or "").strip()]
            body = "\n".join(items)
        else:
            body = str(value).strip()
        if not body:
            return ""
        return f"{heading}:\n{body}" if heading else body

    def _resolve_tag_ids(self, value: Any) -> List[int]:
        """Resolve existing or newly created crm.tag IDs from extracted tag names."""
        if isinstance(value, list):
            raw_items = [str(item).strip() for item in value]
        else:
            raw_items = [part.strip() for part in str(value or "").split(",")]

        names: List[str] = []
        seen_lower: set[str] = set()
        for item in raw_items:
            cleaned = item[:64].strip()
            if not cleaned or cleaned.lower() in seen_lower:
                continue
            seen_lower.add(cleaned.lower())
            names.append(cleaned)
            if len(names) >= 10:
                break

        if not names:
            return []

        Tag = self.env["crm.tag"]
        can_create = Tag.has_access("create")
        resolved_ids: List[int] = []
        for name in names:
            rec = Tag.search([("name", "=ilike", name)], limit=1)
            if not rec and can_create:
                try:
                    with self.env.cr.savepoint():
                        rec = Tag.create({"name": name})
                except Exception as exc:
                    _logger.debug("Skipping CRM tag creation for %r: %s", name, exc)
                    rec = Tag.browse()
            if rec:
                resolved_ids.append(rec.id)
        return resolved_ids

    def validate_for_lead_creation(self, template_snapshot: Dict[str, Any], candidate_data: Dict[str, Any]) -> Dict[str, Any]:
        fields_spec = (template_snapshot or {}).get("fields") or []
        normalized = ValidationService.normalize_extracted_data(
            raw_data=candidate_data or {},
            fields_spec=fields_spec,
        )
        missing_required: List[str] = []
        invalid_errors: List[str] = []

        for field in fields_spec:
            if not field.get("active", True):
                continue
            key = field["key"]
            label = field.get("label") or key
            val = normalized.get(key)
            if val is None or val == [] or val == "":
                if field.get("required"):
                    missing_required.append(label)
                continue
            err = ValidationService._validate_value_against_type_and_rules(val, field)
            if err:
                invalid_errors.append(f"{label}: {err}")

        if missing_required:
            raise ValidationError(
                _("Missing required field(s) for CRM Lead creation: %s") % ", ".join(missing_required)
            )
        if invalid_errors:
            raise ValidationError(
                _("Invalid field value(s): %s") % "; ".join(invalid_errors)
            )
        return normalized

    def build_crm_lead_vals(
        self,
        job,
        normalized_data: Dict[str, Any],
    ) -> Dict[str, Any]:
        """Build strictly allowlisted crm.lead values from template mapping and reviewed data."""
        fields_spec = (job.template_snapshot or {}).get("fields") or []
        lead_fields = self.env["crm.lead"]._fields

        cfg_snap = job.configuration_snapshot or {}
        crm_type = cfg_snap.get("default_crm_type")
        if crm_type not in ("lead", "opportunity"):
            crm_type = "lead"

        vals: Dict[str, Any] = {
            "type": crm_type,
            "ai_extraction_job_id": job.id,
            "ai_generated": True,
            "ai_source_website": job.website_url,
            "company_id": job.company_id.id,
            "user_id": job.requested_by.id,
        }
        try:
            UtmSource = self.env["utm.source"]
            if UtmSource.has_access("read"):
                website_src = UtmSource.search([("name", "=ilike", "Website")], limit=1)
                if website_src:
                    vals["source_id"] = website_src.id
        except AccessError:
            pass

        deferred_state_text: Optional[str] = None
        for field in fields_spec:
            if not field.get("active", True):
                continue
            key = field["key"]
            target = field.get("target_field_name")
            if not target:
                continue
            if target not in CRM_WRITABLE_FIELD_ALLOWLIST:
                raise AICRMError(
                    ErrorCode.CRM_MAPPING_ERROR,
                    f"CRM target field '{target}' is not permitted.",
                )
            if target not in lead_fields:
                raise AICRMError(
                    ErrorCode.CRM_MAPPING_ERROR,
                    f"CRM field '{target}' does not exist on crm.lead.",
                )
            allowed_types = CRM_WRITABLE_FIELD_ALLOWLIST[target]
            if field.get("data_type") not in allowed_types:
                raise AICRMError(
                    ErrorCode.CRM_MAPPING_ERROR,
                    f"Field type '{field.get('data_type')}' is incompatible with '{target}'.",
                )

            val = normalized_data.get(key)
            if val is None or val == [] or val == "":
                continue

            if target == "country_id":
                country_id = self._resolve_country_id(str(val))
                if country_id:
                    vals["country_id"] = country_id
            elif target == "state_id":
                deferred_state_text = str(val)
            elif target == "tag_ids":
                tag_ids = self._resolve_tag_ids(val)
                if tag_ids:
                    existing_tag_ids = vals["_tag_ids_acc"] if "_tag_ids_acc" in vals else []
                    for tid in tag_ids:
                        if tid not in existing_tag_ids:
                            existing_tag_ids.append(tid)
                    vals["_tag_ids_acc"] = existing_tag_ids
            elif target == "description":
                heading = (
                    None
                    if key == "company_description" and not vals.get("description")
                    else (field.get("label") or key)
                )
                html_chunk = self._format_html_description(val, heading=heading)
                if html_chunk:
                    vals["description"] = (
                        f"{vals['description']}{html_chunk}" if vals.get("description") else html_chunk
                    )
            elif lead_fields[target].type == "text":
                # Keep labeled blocks when multiple list/text fields target one Text column (e.g. products + services -> x_product_details)
                use_heading = isinstance(val, list) or bool(vals.get(target))
                chunk = self._format_text_detail(
                    val,
                    heading=(field.get("label") or key) if use_heading else None,
                )
                if chunk:
                    vals[target] = f"{vals[target]}\n\n{chunk}" if vals.get(target) else chunk
            elif isinstance(val, list):
                joined = ", ".join(str(item).strip() for item in val if str(item or "").strip())
                if joined:
                    vals[target] = joined
            else:
                vals[target] = val

        tag_acc = vals.pop("_tag_ids_acc", None)
        if tag_acc:
            vals["tag_ids"] = [(6, 0, tag_acc)]

        if not vals.get("contact_name") and (vals.get("x_firstname") or vals.get("x_lastname")):
            full_contact = " ".join(
                str(part).strip()
                for part in (vals.get("x_firstname"), vals.get("x_lastname"))
                if part
            ).strip()
            if full_contact:
                vals["contact_name"] = full_contact

        if deferred_state_text:
            state_id = self._resolve_state_id(deferred_state_text, vals.get("country_id", False))
            if state_id:
                vals["state_id"] = state_id

        company_name = (
            normalized_data.get("company_name")
            or vals.get("partner_name")
            or job.normalized_domain
            or "Unknown Company"
        )
        vals["name"] = f"Website Lead - {company_name}"
        return vals

    def detect_duplicates(self, job, candidate_data: Dict[str, Any]) -> Dict[str, Any]:
        """Search accessible company-scoped CRM Leads and Jobs for potential duplicates."""
        Lead = self.env["crm.lead"]
        Lead.check_access("read")

        company_scope_domain: List[Any] = (
            ["|", ("company_id", "=", False), ("company_id", "=", job.company_id.id)]
            if job.company_id
            else []
        )

        website_val = candidate_data.get("website") or job.website_url or ""
        try:
            norm_domain = extract_domain(normalize_url(website_val)) if website_val else (job.normalized_domain or "")
        except AICRMError:
            norm_domain = job.normalized_domain or ""

        email_val = normalize_email(candidate_data.get("email"))
        phone_val = phone_digits(candidate_data.get("phone"))
        mobile_val = phone_digits(candidate_data.get("mobile"))
        has_mobile_field = "mobile" in Lead._fields
        company_name_val = candidate_data.get("company_name") or ""
        company_key = company_name_match_key(company_name_val)
        tax_code_val = (candidate_data.get("tax_code") or "").strip()

        or_branches: List[Any] = []
        if norm_domain and norm_domain not in GENERIC_HOSTING_DOMAINS:
            or_branches.extend([
                ("website", "ilike", norm_domain),
                ("ai_source_website", "ilike", norm_domain),
            ])
        if email_val:
            or_branches.append(("email_from", "=ilike", email_val))
        for digits in (phone_val, mobile_val):
            if digits and len(digits) >= 7:
                or_branches.append(("phone", "ilike", digits[-7:]))
                if has_mobile_field:
                    or_branches.append(("mobile", "ilike", digits[-7:]))
        if company_key and len(company_key) >= 3:
            token = company_key.split()[0]
            if len(token) >= 3:
                or_branches.append(("partner_name", "ilike", token))

        candidates = Lead.browse()
        if or_branches:
            or_domain: List[Any] = ["|"] * (len(or_branches) - 1) + or_branches if len(or_branches) > 1 else or_branches
            candidates = Lead.search(company_scope_domain + or_domain, limit=30)

        matches_by_lead: Dict[int, Dict[str, Any]] = {}

        def _add_match(lead_rec, reason: str, confidence: str, score: float):
            if job.lead_id and lead_rec.id == job.lead_id.id:
                return
            entry = matches_by_lead.get(lead_rec.id)
            rank = {"high": 3, "medium": 2, "low": 1}
            if not entry:
                matches_by_lead[lead_rec.id] = {
                    "lead_id": lead_rec.id,
                    "lead_name": lead_rec.name or "",
                    "partner_name": lead_rec.partner_name or "",
                    "website": lead_rec.website or lead_rec.ai_source_website or "",
                    "email": lead_rec.email_from or "",
                    "phone": lead_rec.phone or "",
                    "confidence": confidence,
                    "similarity": round(score, 2),
                    "reasons": [reason],
                }
            else:
                if reason not in entry["reasons"]:
                    entry["reasons"].append(reason)
                if rank.get(confidence, 0) > rank.get(entry["confidence"], 0):
                    entry["confidence"] = confidence
                entry["similarity"] = max(entry["similarity"], round(score, 2))

        for lead in candidates:
            lead_domain = ""
            for site in (lead.website, lead.ai_source_website):
                if site:
                    try:
                        lead_domain = extract_domain(normalize_url(site))
                        break
                    except AICRMError:
                        lead_domain = site.lower()
                        break

            if norm_domain and norm_domain not in GENERIC_HOSTING_DOMAINS and lead_domain == norm_domain:
                _add_match(lead, f"Matching domain: {norm_domain}", "high", 1.0)

            lead_email = normalize_email(lead.email_from)
            if email_val and lead_email == email_val:
                email_domain = email_val.split("@", 1)[-1]
                if email_domain in GENERIC_EMAIL_DOMAINS:
                    _add_match(lead, f"Shared/generic email match: {email_val}", "low", 0.5)
                else:
                    _add_match(lead, f"Matching business email: {email_val}", "high", 0.95)

            lead_phone = phone_digits(lead.phone)
            lead_mobile = phone_digits(lead.mobile) if has_mobile_field else ""
            for digits in (phone_val, mobile_val):
                if not digits or len(digits) < 7:
                    continue
                for existing_digits, display_num in ((lead_phone, lead.phone), (lead_mobile, lead.mobile if has_mobile_field else "")):
                    if existing_digits and len(existing_digits) >= 7 and (
                        digits[-8:] == existing_digits[-8:] or digits == existing_digits
                    ):
                        _add_match(lead, f"Matching phone: {display_num}", "medium", 0.85)

            lead_key = company_name_match_key(lead.partner_name or "")
            if company_key and lead_key:
                if company_key == lead_key:
                    _add_match(lead, f"Matching company name: {lead.partner_name}", "high", 1.0)
                else:
                    ratio = difflib.SequenceMatcher(None, company_key, lead_key).ratio()
                    if ratio >= 0.85:
                        _add_match(lead, f"Similar company name ({int(ratio * 100)}%): {lead.partner_name}", "medium", ratio)

        # Tax code lookup across accessible Leads backed by completed Extraction Jobs or Partners with VAT
        if tax_code_val:
            partner_matches = self.env["res.partner"].search(
                company_scope_domain + [("vat", "=ilike", tax_code_val)],
                limit=5,
            )
            if partner_matches:
                vat_leads = Lead.search(
                    company_scope_domain + [("partner_id", "in", partner_matches.ids)],
                    limit=10,
                )
                for lead in vat_leads:
                    _add_match(lead, f"Matching Partner VAT/Tax Code: {tax_code_val}", "high", 1.0)

            sibling_jobs = self.env["ai.extraction.job"].search([
                ("id", "!=", job.id),
                ("company_id", "=", job.company_id.id),
                ("lead_id", "!=", False),
            ], limit=100)
            for sib in sibling_jobs:
                sib_data = sib.reviewed_data or sib.extracted_data or {}
                sib_tax = str(sib_data.get("tax_code") or "").strip()
                if sib_tax and sib_tax.lower() == tax_code_val.lower() and sib.lead_id:
                    _add_match(sib.lead_id, f"Matching Tax Code: {tax_code_val}", "high", 1.0)

        conf_rank = {"high": 3, "medium": 2, "low": 1}
        matches = sorted(
            matches_by_lead.values(),
            key=lambda m: (conf_rank.get(m["confidence"], 0), m["similarity"]),
            reverse=True,
        )
        return {
            "has_duplicates": bool(matches),
            "strong_duplicate": any(m["confidence"] in ("high", "medium") for m in matches),
            "matches": matches[:10],
        }

    def create_lead_from_job(self, job, force_create: bool = False) -> Dict[str, Any]:
        """Idempotently create a CRM Lead from a reviewed Extraction Job under row-level locking."""
        job._check_job_access(require_write=True)
        job.ensure_one()

        # Lock job row to prevent duplicate concurrent Lead creation
        self.env.cr.execute(
            "SELECT id, lead_id, state FROM ai_extraction_job WHERE id = %s FOR UPDATE",
            (job.id,),
        )
        locked_row = self.env.cr.fetchone()
        job.invalidate_recordset(["lead_id", "state", "reviewed_data", "extracted_data", "cancel_requested"])

        if locked_row and locked_row[1]:
            existing_lead = self.env["crm.lead"].browse(locked_row[1])
            return {
                "created": False,
                "already_exists": True,
                "lead_id": existing_lead.id,
                "lead_name": existing_lead.display_name,
            }

        if job.state == "cancelled" or job.cancel_requested:
            raise UserError(_("Cannot create a CRM Lead from a cancelled Extraction Job."))
        if job.state != "reviewing":
            raise UserError(_("CRM Lead can only be created when job is Ready for Review (current: %s).") % job.state)

        # Explicitly verify user holds CRM Lead create permission (never bypass via sudo)
        Lead = self.env["crm.lead"]
        try:
            Lead.check_access("create")
        except AccessError as exc:
            raise AccessError(
                _("You do not have permission to create CRM Leads in Odoo CRM.")
            ) from exc

        candidate_data = job.reviewed_data if isinstance(job.reviewed_data, dict) and job.reviewed_data else (job.extracted_data or {})
        normalized_data = self.validate_for_lead_creation(job.template_snapshot or {}, candidate_data)

        dup_result = self.detect_duplicates(job, normalized_data)
        if dup_result.get("has_duplicates") and not force_create:
            job.with_context(ai_crm_internal_write=True).write({
                "duplicate_result": dup_result,
            })
            return {
                "created": False,
                "duplicate_warning": True,
                "duplicate_result": dup_result,
            }

        lead_vals = self.build_crm_lead_vals(job, normalized_data)

        try:
            with self.env.cr.savepoint():
                lead = Lead.create(lead_vals)
                now = fields.Datetime.now()
                job.with_context(ai_crm_internal_write=True).write({
                    "reviewed_data": normalized_data,
                    "duplicate_result": dup_result,
                    "lead_id": lead.id,
                    "state": "completed",
                    "confirmed_by": self.env.user.id,
                    "confirmed_at": now,
                    "completed_at": now,
                    "current_step": f"CRM Lead created ({lead.name})",
                })
        except IntegrityError as exc:
            # Fallback if unique constraint triggered
            job.invalidate_recordset(["lead_id", "state"])
            if job.lead_id:
                return {
                    "created": False,
                    "already_exists": True,
                    "lead_id": job.lead_id.id,
                    "lead_name": job.lead_id.display_name,
                }
            raise UserError(_("A CRM Lead has already been linked to this job.")) from exc

        _logger.info(
            "Extraction Job %s confirmed by user %s -> created CRM Lead %s (%s)",
            job.name,
            self.env.user.id,
            lead.id,
            lead.name,
        )
        return {
            "created": True,
            "already_exists": False,
            "lead_id": lead.id,
            "lead_name": lead.name,
            "duplicate_result": dup_result,
        }
