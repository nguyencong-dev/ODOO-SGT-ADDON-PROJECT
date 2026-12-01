"""Read GEAREA CRM and matchmaking data without changing business records."""

import base64
import binascii
from datetime import datetime, time, timedelta
from urllib.parse import urlsplit

import pytz

from odoo import _, fields, models
from odoo.exceptions import ValidationError


class GeareaWeeklyReportWizard(models.TransientModel):
    _name = "gearea.weekly.report.wizard"
    _description = "GEAREA Weekly Report"
    _rec_name = "name"

    name = fields.Char(default="GEAREA Weekly Report", readonly=True)

    start_date = fields.Date(
        string="Start Date",
        required=True,
        default=lambda self: fields.Date.context_today(self) - timedelta(days=6),
    )
    end_date = fields.Date(
        string="End Date",
        required=True,
        default=lambda self: fields.Date.context_today(self),
    )

    def _validate_period(self):
        self.ensure_one()
        if not self.start_date or not self.end_date:
            raise ValidationError(_("Select both report dates."))
        if self.start_date > self.end_date:
            raise ValidationError(_("Start Date must not be later than End Date."))

    def action_generate_pdf(self):
        self._validate_period()
        return self.env.ref(
            "gearea_weekly_report.action_report_weekly_pdf"
        ).report_action(self)

    def _utc_bounds(self, start_date, end_date):
        """Return inclusive local start and exclusive local next-day end in UTC."""
        tz_name = self.env.context.get("tz") or self.env.user.tz or "Asia/Ho_Chi_Minh"
        try:
            user_tz = pytz.timezone(tz_name)
        except pytz.UnknownTimeZoneError:
            user_tz = pytz.UTC
        local_start = user_tz.localize(datetime.combine(start_date, time.min))
        local_stop = user_tz.localize(
            datetime.combine(end_date + timedelta(days=1), time.min)
        )
        return (
            fields.Datetime.to_string(local_start.astimezone(pytz.UTC).replace(tzinfo=None)),
            fields.Datetime.to_string(local_stop.astimezone(pytz.UTC).replace(tzinfo=None)),
        )

    def _won_opportunities(self, start_date, end_date):
        """Fetch currently Won opportunities created in a local-date window."""
        Lead = self.env["crm.lead"].with_context(active_test=False)
        lower, upper = self._utc_bounds(start_date or end_date, end_date)
        domain = [
            ("type", "=", "opportunity"),
            ("won_status", "=", "won"),
            ("create_date", "<", upper),
        ]
        if start_date:
            domain.append(("create_date", ">=", lower))
        return Lead.search(domain, order="create_date asc, id asc")

    def _missing_won_fields(self):
        required_fields = {"won_status"}
        return sorted(required_fields.difference(self.env["crm.lead"]._fields))

    def _count_deals_in_period(self, domain, date_field, start_date, end_date):
        """Count visible deals in a local-date window using a UTC datetime field."""
        lower, upper = self._utc_bounds(start_date or end_date, end_date)
        period_domain = list(domain) + [(date_field, "<", upper)]
        if start_date:
            period_domain.append((date_field, ">=", lower))
        return self.env["crm.lead"].with_context(active_test=False).search_count(period_domain)

    def _crm_kpi_totals(self):
        """Count newly created POOL GEAREA deals and all current Connected deals."""
        unknown = ("?", "?", "?")
        notices = []
        base_domain = [("type", "=", "opportunity")]
        periods = (
            (self.start_date, self.end_date),
            (self.end_date.replace(day=1), self.end_date),
            (None, self.end_date),
        )

        tags = self.env["crm.tag"].search([("name", "=", "POOL GEAREA")])
        if tags:
            collected_domain = base_domain + [("tag_ids", "in", tags.ids)]
            collected = tuple(
                self._count_deals_in_period(collected_domain, "create_date", start, end)
                for start, end in periods
            )
        else:
            collected = unknown
            notices.append(_("CRM tag POOL GEAREA was not found."))

        Stage = self.env["crm.stage"].with_context(active_test=False)
        stages = Stage.search([("name", "=", "2.Connected")])
        if not stages:
            stages = Stage.search([("name", "=", "Connected")])
        if stages:
            connected_domain = base_domain + [("stage_id", "in", stages.ids)]
            inquired = tuple(
                self._count_deals_in_period(connected_domain, "create_date", start, end)
                for start, end in periods
            )
        else:
            inquired = unknown
            notices.append(_("CRM stage 2.Connected was not found."))

        return collected, inquired, " ".join(notices)

    @staticmethod
    def _field_value(record, name):
        return record[name] if name in record._fields else False

    def _zalo_url(self, lead):
        value = self._field_value(lead, "x_url_zalo_group")
        if value:
            url = str(value).strip()
            try:
                parsed = urlsplit(url)
                hostname = parsed.hostname
            except ValueError:
                return ""
            if parsed.scheme == "https" and hostname in {"zalo.me", "www.zalo.me"}:
                return url
        return ""

    @staticmethod
    def _image_data_uri(value):
        if not value:
            return ""
        try:
            encoded = value.encode("ascii") if isinstance(value, str) else value
            raw = base64.b64decode(encoded, validate=True)
        except (ValueError, UnicodeError, binascii.Error):
            return ""
        if raw.startswith(b"\x89PNG\r\n\x1a\n"):
            mime = "image/png"
        elif raw.startswith(b"\xff\xd8\xff"):
            mime = "image/jpeg"
        elif raw.startswith((b"GIF87a", b"GIF89a")):
            mime = "image/gif"
        else:
            return ""
        return "data:%s;base64,%s" % (mime, encoded.decode("ascii"))

    def _latest_note_images(self, leads):
        """Find each deal's newest image attached to a chatter Log note."""
        images = {}
        note_subtype = self.env.ref("mail.mt_note", raise_if_not_found=False)
        if not leads or not note_subtype:
            return images
        notes = self.env["mail.message"].search(
            [
                ("model", "=", "crm.lead"),
                ("res_id", "in", leads.ids),
                ("message_type", "=", "comment"),
                ("subtype_id", "=", note_subtype.id),
                ("attachment_ids", "!=", False),
            ],
            order="date desc, id desc",
        )
        for note in notes:
            if note.res_id in images:
                continue
            attachments = sorted(
                note.attachment_ids,
                key=lambda attachment: (attachment.create_date or datetime.min, attachment.id),
                reverse=True,
            )
            for attachment in attachments:
                if attachment.type != "binary" or not (attachment.mimetype or "").startswith("image/"):
                    continue
                image_data_uri = self._image_data_uri(attachment.datas)
                if image_data_uri:
                    images[note.res_id] = image_data_uri
                    break
        return images

    def _contact_information(self, lead):
        values = []
        for name in ("phone", "mobile", "email_from"):
            value = self._field_value(lead, name)
            if value and str(value).strip() not in values:
                values.append(str(value).strip())
        return "\n".join(values)

    def _matchmaking_line(self, lead, image_data_uri):
        return {
            "company_name": lead.name or "",
            "contact_name": lead.contact_name or "",
            "contact_information": self._contact_information(lead),
            "group_url": self._zalo_url(lead),
            "image_data_uri": image_data_uri,
        }

    def _prepare_report_data(self):
        self._validate_period()
        collected_totals, inquired_totals, kpi_notice = self._crm_kpi_totals()
        missing = self._missing_won_fields()
        if missing:
            mm_totals = ("?", "?", "?")
            mm_lines = []
            mm_notice = _("Won deal data is unavailable: crm.lead is missing %s.") % ", ".join(missing)
        else:
            weekly = self._won_opportunities(self.start_date, self.end_date)
            monthly_start = self.end_date.replace(day=1)
            won_domain = [
                ("type", "=", "opportunity"),
                ("won_status", "=", "won"),
            ]
            monthly_count = self._count_deals_in_period(
                won_domain, "create_date", monthly_start, self.end_date
            )
            cumulative_count = self._count_deals_in_period(
                won_domain, "create_date", None, self.end_date
            )
            mm_totals = (len(weekly), monthly_count, cumulative_count)
            images = self._latest_note_images(weekly)
            mm_lines = [self._matchmaking_line(lead, images.get(lead.id, "")) for lead in weekly]
            mm_notice = ""
            if not weekly:
                mm_notice = _(
                    "No currently Won deals were created between %(start)s and %(end)s."
                ) % {
                    "start": self.start_date.strftime("%d/%m/%Y"),
                    "end": self.end_date.strftime("%d/%m/%Y"),
                }
                if monthly_count:
                    mm_notice += " " + _(
                        "%(count)s currently Won deal(s) were created earlier in the report month."
                    ) % {"count": monthly_count}
        return {
            "week_number": self.end_date.isocalendar().week,
            "generated_date": fields.Date.context_today(self).strftime("%d/%m/%Y"),
            "kpis": [
                ("Published Facebook Posts", "?", "?", "?"),
                ("Approved Facebook Posts", "?", "?", "?"),
                ("Leads Collected", *collected_totals),
                ("Inquired Clients / Leads", *inquired_totals),
                ("Connected Clients to Partners (MM)", *mm_totals),
            ],
            "kpi_notice": kpi_notice,
            "matchmaking_lines": mm_lines,
            "mm_notice": mm_notice,
        }
