from collections import defaultdict
from datetime import date, datetime, time, timedelta
import pytz
from odoo import api, fields, models, _
from odoo.exceptions import UserError

class CrmLostAnalytics(models.AbstractModel):
    _name = 'sgt.crm.lost.analytics'
    _description = 'CRM Lost Deal Analytics Service'

    def _get_timezone(self):
        tz_name = self.env.user.tz or 'UTC'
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
            raise UserError(_("Invalid date. Expected YYYY-MM-DD."))

    def _build_domain(self, filters):
        domain = [('active', '=', False), ('probability', '=', 0)]

        date_from = self._parse_date(filters.get('date_from'))
        date_to = self._parse_date(filters.get('date_to'))

        if date_from and date_to and date_from > date_to:
            raise UserError(_("Date From cannot be after Date To."))

        user_tz = self._get_timezone()

        if date_from:
            local_start = user_tz.localize(datetime.combine(date_from, time.min))
            utc_start = local_start.astimezone(pytz.UTC).replace(tzinfo=None)
            domain.append(('date_closed', '>=', fields.Datetime.to_string(utc_start)))

        if date_to:
            next_date = date_to + timedelta(days=1)
            local_end = user_tz.localize(datetime.combine(next_date, time.min))
            utc_end = local_end.astimezone(pytz.UTC).replace(tzinfo=None)
            domain.append(('date_closed', '<', fields.Datetime.to_string(utc_end)))

        if filters.get('salesperson_id'):
            domain.append(('user_id', '=', int(filters['salesperson_id'])))

        if filters.get('source_id'):
            domain.append(('source_id', '=', int(filters['source_id'])))

        if filters.get('lost_reason_id'):
            domain.append(('lost_reason_id', '=', int(filters['lost_reason_id'])))

        if filters.get('competitor_id'):
            domain.append(('competitor_id', '=', int(filters['competitor_id'])))

        if filters.get('lost_category_id'):
            domain.append(('lost_category_id', '=', int(filters['lost_category_id'])))

        if filters.get('event'):
            domain.append(('lost_event', 'ilike', filters['event'].strip()))

        return domain

    @api.model
    def get_filter_options(self):
        """Return available options for the dashboard filter bar."""
        users = self.env['res.users'].search([('share', '=', False)], order='name')
        sources = self.env['utm.source'].search([], order='name')
        reasons = self.env['crm.lost.reason'].search([], order='name')
        competitors = self.env['crm.competitor'].search([('active', '=', True)], order='name')
        categories = self.env['crm.lost.category'].search([('active', '=', True)], order='sequence, name')

        return {
            'salespeople': [{'id': u.id, 'name': u.name} for u in users],
            'sources': [{'id': s.id, 'name': s.name} for s in sources],
            'reasons': [{'id': r.id, 'name': r.name} for r in reasons],
            'competitors': [{'id': c.id, 'name': c.name} for c in competitors],
            'categories': [{'id': cat.id, 'name': cat.name} for cat in categories],
        }

    @api.model
    def get_dashboard_data(self, filters=None):
        """Calculate and return full metrics and chart breakdowns."""
        filters = filters or {}
        lost_domain = self._build_domain(filters)

        lead_obj = self.env['crm.lead'].with_context(active_test=False)
        lost_leads = lead_obj.search(lost_domain)

        total_lost_deals = len(lost_leads)
        total_lost_revenue = sum(lost_leads.mapped('expected_revenue'))
        avg_lost_deal_value = (total_lost_revenue / total_lost_deals) if total_lost_deals else 0.0

        # Calculate Won count in same timeframe for Win/Lost conversion analysis
        won_domain = [('probability', '=', 100)]
        date_from = self._parse_date(filters.get('date_from'))
        date_to = self._parse_date(filters.get('date_to'))
        user_tz = self._get_timezone()
        if date_from:
            local_start = user_tz.localize(datetime.combine(date_from, time.min))
            utc_start = local_start.astimezone(pytz.UTC).replace(tzinfo=None)
            won_domain.append(('date_closed', '>=', fields.Datetime.to_string(utc_start)))
        if date_to:
            next_date = date_to + timedelta(days=1)
            local_end = user_tz.localize(datetime.combine(next_date, time.min))
            utc_end = local_end.astimezone(pytz.UTC).replace(tzinfo=None)
            won_domain.append(('date_closed', '<', fields.Datetime.to_string(utc_end)))
        if filters.get('salesperson_id'):
            won_domain.append(('user_id', '=', int(filters['salesperson_id'])))
        if filters.get('source_id'):
            won_domain.append(('source_id', '=', int(filters['source_id'])))

        total_won_deals = lead_obj.search_count(won_domain)
        all_closed = total_lost_deals + total_won_deals
        lost_rate = (total_lost_deals / all_closed * 100.0) if all_closed > 0 else 0.0

        # Aggregation helper
        def _aggregate_by(leads, field_name, name_extractor=None):
            groups = defaultdict(lambda: {'count': 0, 'revenue': 0.0, 'label': 'Unassigned'})
            for lead in leads:
                val = getattr(lead, field_name)
                key = val.id if hasattr(val, 'id') else (val or 'None')
                if name_extractor:
                    label = name_extractor(val)
                elif hasattr(val, 'name'):
                    label = val.name or (self.env._('Undefined') if hasattr(self.env, '_') else 'Undefined')
                else:
                    label = str(val) if val else (self.env._('Not Specified') if hasattr(self.env, '_') else 'Not Specified')

                groups[key]['label'] = label
                groups[key]['count'] += 1
                groups[key]['revenue'] += lead.expected_revenue or 0.0

            result = []
            for k, data in groups.items():
                pct = (data['count'] / total_lost_deals * 100.0) if total_lost_deals else 0.0
                result.append({
                    'id': k,
                    'label': data['label'],
                    'count': data['count'],
                    'revenue': round(data['revenue'], 2),
                    'percent': round(pct, 1),
                })
            result.sort(key=lambda x: x['count'], reverse=True)
            return result

        by_reason = _aggregate_by(lost_leads, 'lost_reason_id')
        by_category = _aggregate_by(lost_leads, 'lost_category_id')
        by_competitor = _aggregate_by(lost_leads, 'competitor_id')
        by_salesperson = _aggregate_by(lost_leads, 'user_id')
        by_source = _aggregate_by(lost_leads, 'source_id')

        # Monthly breakdown
        month_groups = defaultdict(lambda: {'count': 0, 'revenue': 0.0})
        for lead in lost_leads:
            if lead.date_closed:
                month_key = lead.date_closed.strftime('%Y-%m')
            elif lead.create_date:
                month_key = lead.create_date.strftime('%Y-%m')
            else:
                month_key = 'Other'
            month_groups[month_key]['count'] += 1
            month_groups[month_key]['revenue'] += lead.expected_revenue or 0.0

        by_month = []
        for m_key in sorted(month_groups.keys()):
            by_month.append({
                'month_key': m_key,
                'label': m_key,
                'count': month_groups[m_key]['count'],
                'revenue': round(month_groups[m_key]['revenue'], 2),
            })

        top_reason = by_reason[0]['label'] if by_reason else _('None')
        top_competitor = by_competitor[0]['label'] if by_competitor else _('None')
        top_source = by_source[0]['label'] if by_source else _('None')

        return {
            'kpis': {
                'total_lost_deals': total_lost_deals,
                'total_lost_revenue': round(total_lost_revenue, 2),
                'avg_lost_deal_value': round(avg_lost_deal_value, 2),
                'total_won_deals': total_won_deals,
                'lost_rate': round(lost_rate, 1),
                'top_reason': top_reason,
                'top_competitor': top_competitor,
                'top_source': top_source,
            },
            'charts': {
                'by_reason': by_reason,
                'by_category': by_category,
                'by_competitor': by_competitor,
                'by_salesperson': by_salesperson,
                'by_source': by_source,
                'by_month': by_month,
            }
        }
