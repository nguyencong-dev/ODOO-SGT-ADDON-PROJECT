from collections import Counter, defaultdict
from datetime import date, datetime, time, timedelta
import pytz
from odoo import api, fields, models
from odoo.exceptions import UserError

class CRMAnalytics(models.AbstractModel):
    _name = "sgt.crm.analytics"
    _description = "CRM Sales Analytics Service"

    def _get_timezone(self):
        tz_name = self.env.user.tz or "UTC"
        try:
            return pytz.timezone(tz_name)
        except pytz.UnknownTimeZoneError:
            return pytz.UTC

    def _parse_date(self, value):
        if not value:
            return None
        try:
            return date.fromisoformat(str(value))
        except ValueError:
            raise UserError("Invalid date. Expected YYYY-MM-DD.")

    def _build_domain(self, filters):
        domain = []
        date_from = self._parse_date(filters.get("date_from"))
        date_to = self._parse_date(filters.get("date_to"))

        if date_from and date_to and date_from > date_to:
            raise UserError("Date From cannot be after Date To.")

        user_tz = self._get_timezone()

        if date_from:
            local_start = user_tz.localize(
                datetime.combine(date_from, time.min)
            )
            utc_start = local_start.astimezone(pytz.UTC).replace(tzinfo=None)
            domain.append((
                "create_date",
                ">=",
                fields.Datetime.to_string(utc_start),
            ))

        if date_to:
            next_date = date_to + timedelta(days=1)
            local_end = user_tz.localize(
                datetime.combine(next_date, time.min)
            )
            utc_end = local_end.astimezone(pytz.UTC).replace(tzinfo=None)
            domain.append((
                "create_date",
                "<",
                fields.Datetime.to_string(utc_end),
            ))

        for filter_key, field_name in [
            ("salesperson_id", "user_id"),
            ("country_id", "country_id"),
            ("source_id", "source_id"),
        ]:
            value = filters.get(filter_key)
            if value:
                try:
                    record_id = int(value)
                except (TypeError, ValueError):
                    raise UserError(f"Invalid filter: {filter_key}")
                domain.append((field_name, "=", record_id))

        event = str(filters.get("event") or "").strip()
        if event:
            domain.append(("x_event", "=", event))

        return domain

    def _source_channel(self, source_name):
        name = str(source_name or "").strip().casefold()
        if name.startswith("facebook"):
            return "facebook"
        if name.startswith("hubspot"):
            return "hubspot"
        if name.startswith("website"):
            return "website"
        return None

    def _empty_bucket(self):
        return {"leads": 0, "deals": 0}

    def _bucket_rows(self, bucket, sort_by_date=False):
        rows = []
        for label, values in bucket.items():
            rows.append({
                "label": label,
                "leads": values["leads"],
                "deals": values["deals"],
                "total": values["leads"] + values["deals"],
            })

        if sort_by_date:
            rows.sort(key=lambda item: item["label"])
        else:
            rows.sort(
                key=lambda item: (
                    -item["total"],
                    item["label"].casefold(),
                )
            )

        return rows

    @api.model
    def get_filter_options(self):
        Lead = self.env["crm.lead"].with_context(active_test=False)
        records = Lead.search([])
        users = records.mapped("user_id")
        countries = records.mapped("country_id")
        sources = records.mapped("source_id")
        events = sorted({
            record.x_event.strip()
            for record in records
            if record.x_event and record.x_event.strip()
        })

        def format_options(recordset):
            ordered = sorted(
                recordset,
                key=lambda record: (record.display_name or "").casefold(),
            )
            return [
                {"value": record.id, "label": record.display_name}
                for record in ordered
            ]

        return {
            "salespeople": format_options(users),
            "countries": format_options(countries),
            "sources": format_options(sources),
            "events": [{"value": event, "label": event} for event in events],
        }

    @api.model
    def get_dashboard_data(self, filters=None):
        filters = filters or {}
        if not isinstance(filters, dict):
            raise UserError("Invalid dashboard filters.")

        domain = self._build_domain(filters)
        Lead = self.env["crm.lead"].with_context(active_test=False)
        records = Lead.search(domain)
        user_tz = self._get_timezone()

        kpis = {
            "total_leads": 0,
            "total_deals": 0,
            "won": 0,
            "lost": 0,
            "conversion_rate": 0.0,
            "revenue": 0.0,
            "avg_deal_value": 0.0,
            "facebook_leads": 0,
            "hubspot_leads": 0,
            "website_leads": 0,
        }
        by_day = defaultdict(self._empty_bucket)
        by_salesperson = defaultdict(self._empty_bucket)
        by_event = defaultdict(self._empty_bucket)
        by_source = defaultdict(self._empty_bucket)
        by_stage = Counter()
        revenue = 0.0

        for record in records:
            is_lead = record.type == "lead"
            is_deal = record.type == "opportunity"

            if not (is_lead or is_deal):
                continue

            category = "leads" if is_lead else "deals"

            if is_lead:
                kpis["total_leads"] += 1
            if is_deal:
                kpis["total_deals"] += 1

            is_won = bool(
                is_deal and record.stage_id and record.stage_id.is_won
            )
            is_lost = bool(
                is_deal
                and not is_won
                and (not record.active or record.lost_reason_id)
            )

            if is_won:
                kpis["won"] += 1
                revenue += float(record.expected_revenue or 0.0)
            elif is_lost:
                kpis["lost"] += 1

            if is_deal:
                if is_lost:
                    stage_name = "Lost"
                elif record.stage_id:
                    stage_name = record.stage_id.name
                else:
                    stage_name = "No Stage"
                by_stage[stage_name] += 1

            if record.create_date:
                create_date = pytz.UTC.localize(
                    record.create_date
                ).astimezone(user_tz).date().isoformat()
            else:
                create_date = "Unknown"
            by_day[create_date][category] += 1

            salesperson = (
                record.user_id.display_name
                if record.user_id else "Unassigned"
            )
            by_salesperson[salesperson][category] += 1

            event = (record.x_event or "").strip() or "No Event"
            by_event[event][category] += 1

            source = record.source_id.name if record.source_id else "No Source"
            by_source[source][category] += 1

            if is_lead:
                channel = self._source_channel(source)
                if channel:
                    kpis[f"{channel}_leads"] += 1

        kpis["revenue"] = round(revenue, 2)

        if kpis["total_deals"]:
            kpis["conversion_rate"] = round(
                100.0 * kpis["won"] / kpis["total_deals"],
                2,
            )

        if kpis["won"]:
            kpis["avg_deal_value"] = round(
                revenue / kpis["won"],
                2,
            )

        charts = {
            "by_day": self._bucket_rows(by_day, sort_by_date=True),
            "by_stage": [
                {"label": name, "count": count}
                for name, count in sorted(
                    by_stage.items(),
                    key=lambda item: (-item[1], item[0]),
                )
            ],
            "by_salesperson": self._bucket_rows(by_salesperson),
            "by_event": self._bucket_rows(by_event),
            "by_source": self._bucket_rows(by_source),
        }

        return {
            "kpis": kpis,
            "charts": charts,
            "meta": {
                "record_count": len(records),
                "timezone": str(user_tz),
                "date_field": "create_date",
                "revenue_definition": "Expected revenue of Won opportunities",
                "conversion_definition": "Won / Total Opportunities",
            },
        }