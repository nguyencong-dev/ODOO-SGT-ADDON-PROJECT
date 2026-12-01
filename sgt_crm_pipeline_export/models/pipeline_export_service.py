# -*- coding: utf-8 -*-
from collections import defaultdict
from datetime import datetime
import io

import pytz
import xlsxwriter

from odoo import _, api, fields, models
from odoo.exceptions import AccessError


class CrmPipelineExportService(models.AbstractModel):
    _name = "sgt.crm.pipeline.export.service"
    _description = "CRM Pipeline Excel Export Service"

    SUMMARY_SHEET = "Summary"
    DETAIL_SHEET = "Pipeline Detail"

    DETAIL_COLUMNS = [
        ("#", 6, "center"),
        ("Deal", 38, "left"),
        ("Stage", 18, "center"),
        ("Status", 12, "center"),
        ("Owner", 22, "left"),
        ("Sales Team", 28, "left"),
        ("Amount", 19, "right"),
        ("Source", 20, "left"),
        ("Event", 26, "left"),
        ("Create Date", 14, "center"),
        ("Close Date", 14, "center"),
    ]

    # ------------------------------------------------------------------
    # Data extraction helpers
    # ------------------------------------------------------------------

    def _check_manager_access(self):
        if not self.env.user.has_group("sales_team.group_sale_manager"):
            raise AccessError(_("Only Sales Managers are allowed to export the CRM pipeline."))

    def _get_user_timezone(self):
        tz_name = self.env.context.get("tz") or self.env.user.tz or "Asia/Ho_Chi_Minh"
        try:
            return pytz.timezone(tz_name)
        except pytz.UnknownTimeZoneError:
            return pytz.UTC

    @staticmethod
    def _to_local_date(dt_value, user_tz):
        if not dt_value:
            return None
        if isinstance(dt_value, datetime):
            utc_dt = pytz.UTC.localize(dt_value) if dt_value.tzinfo is None else dt_value.astimezone(pytz.UTC)
            return utc_dt.astimezone(user_tz).date()
        return dt_value

    @staticmethod
    def _lead_status(lead):
        if lead.won_status == "won" or (lead.stage_id and lead.stage_id.is_won) or lead.probability == 100.0:
            return "Won"
        if lead.won_status == "lost" or (not lead.active and lead.probability == 0.0):
            return "Lost"
        return "Open"

    @staticmethod
    def _lead_source(lead):
        if lead.source_id:
            return lead.source_id.name or "No Source"
        if "source_channel" in lead._fields and lead.source_channel:
            selection = dict(lead._fields["source_channel"].selection)
            return selection.get(lead.source_channel, lead.source_channel)
        return "No Source"

    @staticmethod
    def _lead_event(lead):
        if "x_event" in lead._fields and lead.x_event:
            return str(lead.x_event).strip()
        if "lost_event" in lead._fields and lead.lost_event:
            return str(lead.lost_event).strip()
        return ""

    @staticmethod
    def _currency_num_format(currency):
        if not currency:
            return "#,##0"
        symbol = (currency.symbol or currency.name or "").replace('"', "")
        decimals = max(0, int(currency.decimal_places or 0))
        base = "#,##0" if decimals == 0 else "#,##0." + ("0" * decimals)
        if not symbol:
            return base
        if currency.position == "before":
            return f'"{symbol}"{base}'
        return f'{base}" {symbol}"'

    def _prepare_rows(self, leads, user_tz):
        rows = []
        for idx, lead in enumerate(leads, start=1):
            rows.append(
                {
                    "index": idx,
                    "deal": (lead.name or "").strip() or f"Lead #{lead.id}",
                    "stage": lead.stage_id.name if lead.stage_id else "No Stage",
                    "stage_seq": lead.stage_id.sequence if lead.stage_id else 9999,
                    "status": self._lead_status(lead),
                    "owner": lead.user_id.name if lead.user_id else "Unassigned",
                    "team": lead.team_id.name if lead.team_id else "No Team",
                    "amount": float(lead.expected_revenue or 0.0),
                    "source": self._lead_source(lead),
                    "event": self._lead_event(lead),
                    "create_date": self._to_local_date(lead.create_date, user_tz),
                    "close_date": self._to_local_date(lead.date_closed, user_tz),
                }
            )
        return rows

    @staticmethod
    def _aggregate_dimension(rows, key_fn, sort_mode="amount_desc", blank_label=None):
        buckets = defaultdict(lambda: {"count": 0, "won_count": 0, "amount": 0.0, "won_amount": 0.0, "seq": 9999})
        for row in rows:
            label, seq = key_fn(row)
            if not label:
                if blank_label is None:
                    continue
                label = blank_label
            bucket = buckets[label]
            bucket["count"] += 1
            bucket["amount"] += row["amount"]
            bucket["seq"] = min(bucket["seq"], seq)
            if row["status"] == "Won":
                bucket["won_count"] += 1
                bucket["won_amount"] += row["amount"]

        items = [
            {
                "label": label,
                "count": data["count"],
                "won_count": data["won_count"],
                "amount": data["amount"],
                "won_amount": data["won_amount"],
                "seq": data["seq"],
            }
            for label, data in buckets.items()
        ]
        if sort_mode == "stage_seq":
            items.sort(key=lambda item: (item["seq"], -item["amount"], item["label"]))
        else:
            items.sort(key=lambda item: (-item["amount"], -item["count"], item["label"]))
        return items

    # ------------------------------------------------------------------
    # Workbook styling
    # ------------------------------------------------------------------

    @staticmethod
    def _build_formats(workbook, currency_fmt):
        base_font = {"font_name": "Calibri", "font_size": 10}
        border_thin = {"border": 1, "border_color": "#D9E1F2"}

        return {
            "banner": workbook.add_format({
                **base_font, "font_size": 14, "bold": True, "font_color": "#FFFFFF",
                "bg_color": "#1B365D", "align": "left", "valign": "vcenter", "indent": 1,
            }),
            "subtitle": workbook.add_format({
                **base_font, "font_size": 9.5, "font_color": "#334155",
                "bg_color": "#EEF3F8", "align": "left", "valign": "vcenter", "indent": 1,
                "bottom": 1, "bottom_color": "#CBD5E1",
            }),
            "section": workbook.add_format({
                **base_font, "font_size": 11, "bold": True, "font_color": "#1B365D",
                "bg_color": "#E2E8F0", "align": "left", "valign": "vcenter", "indent": 1,
                "border": 1, "border_color": "#CBD5E1",
            }),
            "kpi_label": workbook.add_format({
                **base_font, "font_size": 9, "bold": True, "font_color": "#475569",
                "bg_color": "#F8FAFC", "align": "center", "valign": "vcenter",
                "top": 1, "left": 1, "right": 1, "border_color": "#CBD5E1",
            }),
            "kpi_int": workbook.add_format({
                **base_font, "font_size": 13, "bold": True, "font_color": "#0F172A",
                "bg_color": "#FFFFFF", "align": "center", "valign": "vcenter",
                "num_format": "#,##0", "bottom": 2, "left": 1, "right": 1,
                "bottom_color": "#1F4E78", "left_color": "#CBD5E1", "right_color": "#CBD5E1",
            }),
            "kpi_pct": workbook.add_format({
                **base_font, "font_size": 13, "bold": True, "font_color": "#166534",
                "bg_color": "#FFFFFF", "align": "center", "valign": "vcenter",
                "num_format": "0.0%", "bottom": 2, "left": 1, "right": 1,
                "bottom_color": "#1F4E78", "left_color": "#CBD5E1", "right_color": "#CBD5E1",
            }),
            "kpi_money": workbook.add_format({
                **base_font, "font_size": 12, "bold": True, "font_color": "#1B365D",
                "bg_color": "#FFFFFF", "align": "center", "valign": "vcenter",
                "num_format": currency_fmt, "bottom": 2, "left": 1, "right": 1,
                "bottom_color": "#1F4E78", "left_color": "#CBD5E1", "right_color": "#CBD5E1",
            }),
            "kpi_text": workbook.add_format({
                **base_font, "font_size": 12, "bold": True, "font_color": "#0F172A",
                "bg_color": "#FFFFFF", "align": "center", "valign": "vcenter",
                "bottom": 2, "left": 1, "right": 1,
                "bottom_color": "#1F4E78", "left_color": "#CBD5E1", "right_color": "#CBD5E1",
            }),
            "th_left": workbook.add_format({
                **base_font, "bold": True, "font_color": "#FFFFFF", "bg_color": "#1F4E78",
                "align": "left", "valign": "vcenter", "text_wrap": True, **border_thin,
            }),
            "th_center": workbook.add_format({
                **base_font, "bold": True, "font_color": "#FFFFFF", "bg_color": "#1F4E78",
                "align": "center", "valign": "vcenter", "text_wrap": True, **border_thin,
            }),
            "th_right": workbook.add_format({
                **base_font, "bold": True, "font_color": "#FFFFFF", "bg_color": "#1F4E78",
                "align": "right", "valign": "vcenter", "text_wrap": True, **border_thin,
            }),
            "cell_left_even": workbook.add_format({
                **base_font, "bg_color": "#FFFFFF", "align": "left", "valign": "vcenter",
                "text_wrap": True, **border_thin,
            }),
            "cell_left_odd": workbook.add_format({
                **base_font, "bg_color": "#F8FAFC", "align": "left", "valign": "vcenter",
                "text_wrap": True, **border_thin,
            }),
            "cell_center_even": workbook.add_format({
                **base_font, "bg_color": "#FFFFFF", "align": "center", "valign": "vcenter",
                **border_thin,
            }),
            "cell_center_odd": workbook.add_format({
                **base_font, "bg_color": "#F8FAFC", "align": "center", "valign": "vcenter",
                **border_thin,
            }),
            "cell_int_even": workbook.add_format({
                **base_font, "bg_color": "#FFFFFF", "align": "center", "valign": "vcenter",
                "num_format": "#,##0", **border_thin,
            }),
            "cell_int_odd": workbook.add_format({
                **base_font, "bg_color": "#F8FAFC", "align": "center", "valign": "vcenter",
                "num_format": "#,##0", **border_thin,
            }),
            "cell_pct_even": workbook.add_format({
                **base_font, "bg_color": "#FFFFFF", "align": "right", "valign": "vcenter",
                "num_format": "0.0%", **border_thin,
            }),
            "cell_pct_odd": workbook.add_format({
                **base_font, "bg_color": "#F8FAFC", "align": "right", "valign": "vcenter",
                "num_format": "0.0%", **border_thin,
            }),
            "cell_money_even": workbook.add_format({
                **base_font, "bg_color": "#FFFFFF", "align": "right", "valign": "vcenter",
                "num_format": currency_fmt, **border_thin,
            }),
            "cell_money_odd": workbook.add_format({
                **base_font, "bg_color": "#F8FAFC", "align": "right", "valign": "vcenter",
                "num_format": currency_fmt, **border_thin,
            }),
            "cell_date_even": workbook.add_format({
                **base_font, "bg_color": "#FFFFFF", "align": "center", "valign": "vcenter",
                "num_format": "yyyy-mm-dd", **border_thin,
            }),
            "cell_date_odd": workbook.add_format({
                **base_font, "bg_color": "#F8FAFC", "align": "center", "valign": "vcenter",
                "num_format": "yyyy-mm-dd", **border_thin,
            }),
            "status_won": workbook.add_format({
                **base_font, "bold": True, "font_color": "#166534", "bg_color": "#DCFCE7",
                "align": "center", "valign": "vcenter", **border_thin,
            }),
            "status_open": workbook.add_format({
                **base_font, "bold": True, "font_color": "#1E40AF", "bg_color": "#DBEAFE",
                "align": "center", "valign": "vcenter", **border_thin,
            }),
            "status_lost": workbook.add_format({
                **base_font, "bold": True, "font_color": "#991B1B", "bg_color": "#FEE2E2",
                "align": "center", "valign": "vcenter", **border_thin,
            }),
            "total_label": workbook.add_format({
                **base_font, "bold": True, "font_color": "#102A43", "bg_color": "#D9E2EC",
                "align": "left", "valign": "vcenter",
                "top": 1, "bottom": 6, "left": 1, "right": 1, "border_color": "#1F4E78",
            }),
            "total_deals": workbook.add_format({
                **base_font, "bold": True, "font_color": "#102A43", "bg_color": "#D9E2EC",
                "align": "left", "valign": "vcenter", "num_format": '0" deals"',
                "top": 1, "bottom": 6, "left": 1, "right": 1, "border_color": "#1F4E78",
            }),
            "total_int": workbook.add_format({
                **base_font, "bold": True, "font_color": "#102A43", "bg_color": "#D9E2EC",
                "align": "center", "valign": "vcenter", "num_format": "#,##0",
                "top": 1, "bottom": 6, "left": 1, "right": 1, "border_color": "#1F4E78",
            }),
            "total_pct": workbook.add_format({
                **base_font, "bold": True, "font_color": "#102A43", "bg_color": "#D9E2EC",
                "align": "right", "valign": "vcenter", "num_format": "0.0%",
                "top": 1, "bottom": 6, "left": 1, "right": 1, "border_color": "#1F4E78",
            }),
            "total_money": workbook.add_format({
                **base_font, "bold": True, "font_color": "#102A43", "bg_color": "#D9E2EC",
                "align": "right", "valign": "vcenter", "num_format": currency_fmt,
                "top": 1, "bottom": 6, "left": 1, "right": 1, "border_color": "#1F4E78",
            }),
            "empty_notice": workbook.add_format({
                **base_font, "italic": True, "font_color": "#64748B", "bg_color": "#F8FAFC",
                "align": "center", "valign": "vcenter", **border_thin,
            }),
        }

    # ------------------------------------------------------------------
    # Sheet writers
    # ------------------------------------------------------------------

    def _write_detail_sheet(self, ws, formats, rows, metadata):
        ws.hide_gridlines(2)
        ws.set_zoom(100)
        ws.set_landscape()
        ws.fit_to_pages(1, 0)

        last_col = len(self.DETAIL_COLUMNS) - 1
        ws.set_row(0, 30)
        ws.set_row(1, 22)
        ws.set_row(2, 8)
        ws.set_row(3, 28)

        ws.merge_range(0, 0, 0, last_col, "CRM PIPELINE EXPORT — DETAILED DEALS", formats["banner"])
        subtitle = (
            f"Company: {metadata['company_name']}   |   "
            f"Exported: {metadata['exported_at']}   |   "
            f"By: {metadata['exported_by']}   |   "
            f"Filters: {metadata['filter_summary']}"
        )
        ws.merge_range(1, 0, 1, last_col, subtitle, formats["subtitle"])

        col_widths = [w for _, w, _ in self.DETAIL_COLUMNS]
        for col_idx, (title, _width, align) in enumerate(self.DETAIL_COLUMNS):
            th_fmt = formats[f"th_{align}"]
            ws.write_string(3, col_idx, title, th_fmt)

        start_row = 4
        total_revenue = sum(r["amount"] for r in rows)

        if rows:
            for offset, row in enumerate(rows):
                r_idx = start_row + offset
                suffix = "even" if offset % 2 == 0 else "odd"
                row_height = 34 if len(row["deal"]) > 44 or len(row["event"]) > 30 else 22
                ws.set_row(r_idx, row_height)

                ws.write_number(r_idx, 0, row["index"], formats[f"cell_int_{suffix}"])
                ws.write_string(r_idx, 1, row["deal"], formats[f"cell_left_{suffix}"])
                ws.write_string(r_idx, 2, row["stage"], formats[f"cell_center_{suffix}"])

                status_fmt = formats.get(f"status_{row['status'].lower()}", formats[f"cell_center_{suffix}"])
                ws.write_string(r_idx, 3, row["status"], status_fmt)

                ws.write_string(r_idx, 4, row["owner"], formats[f"cell_left_{suffix}"])
                ws.write_string(r_idx, 5, row["team"], formats[f"cell_left_{suffix}"])
                ws.write_number(r_idx, 6, row["amount"], formats[f"cell_money_{suffix}"])
                ws.write_string(r_idx, 7, row["source"], formats[f"cell_left_{suffix}"])
                ws.write_string(r_idx, 8, row["event"], formats[f"cell_left_{suffix}"])

                if row["create_date"]:
                    ws.write_datetime(r_idx, 9, row["create_date"], formats[f"cell_date_{suffix}"])
                else:
                    ws.write_blank(r_idx, 9, None, formats[f"cell_center_{suffix}"])

                if row["close_date"]:
                    ws.write_datetime(r_idx, 10, row["close_date"], formats[f"cell_date_{suffix}"])
                else:
                    ws.write_blank(r_idx, 10, None, formats[f"cell_center_{suffix}"])

                # Dynamically expand column widths within readable limits
                col_widths[1] = min(48, max(col_widths[1], len(row["deal"]) + 3))
                col_widths[4] = min(30, max(col_widths[4], len(row["owner"]) + 3))
                col_widths[5] = min(36, max(col_widths[5], len(row["team"]) + 3))
                col_widths[7] = min(28, max(col_widths[7], len(row["source"]) + 3))
                if row["event"]:
                    col_widths[8] = min(34, max(col_widths[8], len(row["event"]) + 3))

            total_row = start_row + len(rows)
            start_xl = start_row + 1
            end_xl = start_row + len(rows)

            ws.set_row(total_row, 26)
            ws.write_string(total_row, 0, "TOTAL", formats["total_label"])
            ws.write_formula(total_row, 1, f"=COUNTA(B{start_xl}:B{end_xl})", formats["total_deals"], len(rows))
            for col_idx in range(2, 6):
                ws.write_blank(total_row, col_idx, None, formats["total_label"])
            ws.write_formula(total_row, 6, f"=SUM(G{start_xl}:G{end_xl})", formats["total_money"], total_revenue)
            for col_idx in range(7, last_col + 1):
                ws.write_blank(total_row, col_idx, None, formats["total_label"])

            ws.autofilter(3, 0, end_xl - 1, last_col)
        else:
            ws.set_row(start_row, 26)
            ws.merge_range(
                start_row, 0, start_row, last_col,
                "No pipeline opportunities match the selected filters.",
                formats["empty_notice"],
            )
            total_row = start_row + 1
            ws.set_row(total_row, 26)
            ws.write_string(total_row, 0, "TOTAL", formats["total_label"])
            ws.write_number(total_row, 1, 0, formats["total_deals"])
            for col_idx in range(2, 6):
                ws.write_blank(total_row, col_idx, None, formats["total_label"])
            ws.write_number(total_row, 6, 0.0, formats["total_money"])
            for col_idx in range(7, last_col + 1):
                ws.write_blank(total_row, col_idx, None, formats["total_label"])

        for col_idx, width in enumerate(col_widths):
            ws.set_column(col_idx, col_idx, width)
        ws.freeze_panes(4, 0)

    def _write_breakdown_table(self, ws, formats, start_row, section_title, dim_label, items, detail_col_letter, detail_bounds, is_event_table=False):
        """Write one summary breakdown table and return (next_row, data_start_xl, data_end_xl)."""
        ws.set_row(start_row, 24)
        ws.merge_range(start_row, 0, start_row, 5, section_title, formats["section"])

        header_row = start_row + 1
        ws.set_row(header_row, 24)
        headers = [
            (dim_label, "left"),
            ("Deals", "center"),
            ("Won Deals", "center"),
            ("Total Amount", "right"),
            ("Won Amount", "right"),
            ("% Share", "right"),
        ]
        for col_idx, (title, align) in enumerate(headers):
            ws.write_string(header_row, col_idx, title, formats[f"th_{align}"])

        data_start_row = header_row + 1
        total_count = sum(item["count"] for item in items)
        total_won_count = sum(item["won_count"] for item in items)
        total_amount = sum(item["amount"] for item in items)
        total_won_amount = sum(item["won_amount"] for item in items)

        if not items:
            ws.set_row(data_start_row, 22)
            ws.merge_range(data_start_row, 0, data_start_row, 5, "No data available.", formats["empty_notice"])
            return data_start_row + 2, None, None

        total_row = data_start_row + len(items)
        total_xl = total_row + 1
        d_sheet = f"'{self.DETAIL_SHEET}'"
        start_xl, end_xl = detail_bounds

        named_count = sum(1 for item in items if item["label"] != "(No Event)")
        for idx, item in enumerate(items):
            r_idx = data_start_row + idx
            r_xl = r_idx + 1
            suffix = "even" if idx % 2 == 0 else "odd"
            ws.set_row(r_idx, 20)

            ws.write_string(r_idx, 0, item["label"], formats[f"cell_left_{suffix}"])
            share = (item["amount"] / total_amount) if total_amount else 0.0

            if start_xl and end_xl:
                if is_event_table and item["label"] == "(No Event)":
                    # Reconcile non-event deals as Pipeline Total minus sum of named event rows
                    if named_count > 0:
                        first_xl = data_start_row + 1
                        prev_xl = data_start_row + named_count
                        ws.write_formula(r_idx, 1, f"=COUNTA({d_sheet}!B{start_xl}:B{end_xl})-SUM(B{first_xl}:B{prev_xl})", formats[f"cell_int_{suffix}"], item["count"])
                        ws.write_formula(r_idx, 2, f'=COUNTIF({d_sheet}!D{start_xl}:D{end_xl},"Won")-SUM(C{first_xl}:C{prev_xl})', formats[f"cell_int_{suffix}"], item["won_count"])
                        ws.write_formula(r_idx, 3, f"=SUM({d_sheet}!G{start_xl}:G{end_xl})-SUM(D{first_xl}:D{prev_xl})", formats[f"cell_money_{suffix}"], item["amount"])
                        ws.write_formula(r_idx, 4, f'=SUMIF({d_sheet}!D{start_xl}:D{end_xl},"Won",{d_sheet}!G{start_xl}:G{end_xl})-SUM(E{first_xl}:E{prev_xl})', formats[f"cell_money_{suffix}"], item["won_amount"])
                    else:
                        ws.write_formula(r_idx, 1, f"=COUNTA({d_sheet}!B{start_xl}:B{end_xl})", formats[f"cell_int_{suffix}"], item["count"])
                        ws.write_formula(r_idx, 2, f'=COUNTIF({d_sheet}!D{start_xl}:D{end_xl},"Won")', formats[f"cell_int_{suffix}"], item["won_count"])
                        ws.write_formula(r_idx, 3, f"=SUM({d_sheet}!G{start_xl}:G{end_xl})", formats[f"cell_money_{suffix}"], item["amount"])
                        ws.write_formula(r_idx, 4, f'=SUMIF({d_sheet}!D{start_xl}:D{end_xl},"Won",{d_sheet}!G{start_xl}:G{end_xl})', formats[f"cell_money_{suffix}"], item["won_amount"])
                else:
                    crit_range = f"{d_sheet}!${detail_col_letter}${start_xl}:${detail_col_letter}${end_xl}"
                    status_range = f"{d_sheet}!$D${start_xl}:$D${end_xl}"
                    amt_range = f"{d_sheet}!$G${start_xl}:$G${end_xl}"
                    ws.write_formula(r_idx, 1, f"=COUNTIF({crit_range},A{r_xl})", formats[f"cell_int_{suffix}"], item["count"])
                    ws.write_formula(r_idx, 2, f'=COUNTIFS({crit_range},A{r_xl},{status_range},"Won")', formats[f"cell_int_{suffix}"], item["won_count"])
                    ws.write_formula(r_idx, 3, f"=SUMIF({crit_range},A{r_xl},{amt_range})", formats[f"cell_money_{suffix}"], item["amount"])
                    ws.write_formula(r_idx, 4, f'=SUMIFS({amt_range},{crit_range},A{r_xl},{status_range},"Won")', formats[f"cell_money_{suffix}"], item["won_amount"])
                ws.write_formula(r_idx, 5, f"=IFERROR(D{r_xl}/$D${total_xl},0)", formats[f"cell_pct_{suffix}"], share)
            else:
                ws.write_number(r_idx, 1, item["count"], formats[f"cell_int_{suffix}"])
                ws.write_number(r_idx, 2, item["won_count"], formats[f"cell_int_{suffix}"])
                ws.write_number(r_idx, 3, item["amount"], formats[f"cell_money_{suffix}"])
                ws.write_number(r_idx, 4, item["won_amount"], formats[f"cell_money_{suffix}"])
                ws.write_number(r_idx, 5, share, formats[f"cell_pct_{suffix}"])

        ws.set_row(total_row, 23)
        data_first_xl = data_start_row + 1
        data_last_xl = data_start_row + len(items)
        ws.write_string(total_row, 0, "Total", formats["total_label"])
        ws.write_formula(total_row, 1, f"=SUM(B{data_first_xl}:B{data_last_xl})", formats["total_int"], total_count)
        ws.write_formula(total_row, 2, f"=SUM(C{data_first_xl}:C{data_last_xl})", formats["total_int"], total_won_count)
        ws.write_formula(total_row, 3, f"=SUM(D{data_first_xl}:D{data_last_xl})", formats["total_money"], total_amount)
        ws.write_formula(total_row, 4, f"=SUM(E{data_first_xl}:E{data_last_xl})", formats["total_money"], total_won_amount)
        ws.write_formula(total_row, 5, f"=SUM(F{data_first_xl}:F{data_last_xl})", formats["total_pct"], 1.0 if total_amount else 0.0)

        return total_row + 2, data_first_xl, data_last_xl

    def _add_summary_charts(self, workbook, ws, chart_ranges):
        s_sheet = f"'{self.SUMMARY_SHEET}'"

        # Chart 1: Column chart - Pipeline Amount & Won Amount by Stage
        stage_start, stage_end = chart_ranges.get("stage", (None, None))
        if stage_start and stage_end:
            stage_chart = workbook.add_chart({"type": "column"})
            stage_chart.add_series({
                "name": "Total Pipeline",
                "categories": f"={s_sheet}!$A${stage_start}:$A${stage_end}",
                "values": f"={s_sheet}!$D${stage_start}:$D${stage_end}",
                "fill": {"color": "#1F4E78"},
                "data_labels": {"value": False},
            })
            stage_chart.add_series({
                "name": "Won Revenue",
                "categories": f"={s_sheet}!$A${stage_start}:$A${stage_end}",
                "values": f"={s_sheet}!$E${stage_start}:$E${stage_end}",
                "fill": {"color": "#16A34A"},
            })
            stage_chart.set_title({"name": "Pipeline Revenue by Stage", "name_font": {"size": 12, "bold": True, "color": "#1B365D"}})
            stage_chart.set_x_axis({"name": "Stage"})
            stage_chart.set_y_axis({"name": "Amount", "major_gridlines": {"visible": True, "line": {"color": "#E2E8F0"}}})
            stage_chart.set_legend({"position": "top"})
            stage_chart.set_size({"width": 640, "height": 310})
            stage_chart.set_style(10)
            ws.insert_chart("H4", stage_chart)

        # Chart 2: Horizontal Bar Chart - Pipeline Revenue by Owner (top 10)
        owner_start, owner_end = chart_ranges.get("owner", (None, None))
        if owner_start and owner_end:
            capped_owner_end = min(owner_end, owner_start + 9)
            owner_chart = workbook.add_chart({"type": "bar"})
            owner_chart.add_series({
                "name": "Total Pipeline",
                "categories": f"={s_sheet}!$A${owner_start}:$A${capped_owner_end}",
                "values": f"={s_sheet}!$D${owner_start}:$D${capped_owner_end}",
                "fill": {"color": "#2B6CB0"},
            })
            owner_chart.add_series({
                "name": "Won Revenue",
                "categories": f"={s_sheet}!$A${owner_start}:$A${capped_owner_end}",
                "values": f"={s_sheet}!$E${owner_start}:$E${capped_owner_end}",
                "fill": {"color": "#16A34A"},
            })
            owner_chart.set_title({"name": "Pipeline Revenue by Owner", "name_font": {"size": 12, "bold": True, "color": "#1B365D"}})
            owner_chart.set_x_axis({"name": "Amount", "major_gridlines": {"visible": True, "line": {"color": "#E2E8F0"}}})
            owner_chart.set_y_axis({"reverse": True})
            owner_chart.set_legend({"position": "top"})
            owner_chart.set_size({"width": 640, "height": 330})
            owner_chart.set_style(10)
            ws.insert_chart("H21", owner_chart)

        # Chart 3: Doughnut Chart - Pipeline Share by Source
        source_start, source_end = chart_ranges.get("source", (None, None))
        if source_start and source_end:
            source_chart = workbook.add_chart({"type": "doughnut"})
            source_chart.add_series({
                "name": "Amount by Source",
                "categories": f"={s_sheet}!$A${source_start}:$A${source_end}",
                "values": f"={s_sheet}!$D${source_start}:$D${source_end}",
                "data_labels": {"percentage": True, "leader_lines": True},
            })
            source_chart.set_title({"name": "Pipeline Amount Share by Source", "name_font": {"size": 12, "bold": True, "color": "#1B365D"}})
            source_chart.set_legend({"position": "right"})
            source_chart.set_size({"width": 640, "height": 310})
            source_chart.set_style(10)
            ws.insert_chart("H39", source_chart)

    def _write_summary_sheet(self, workbook, ws, formats, rows, metadata):
        ws.hide_gridlines(2)
        ws.set_zoom(95)
        ws.set_landscape()
        ws.fit_to_pages(1, 0)

        col_widths = [28, 13, 13, 20, 20, 15, 3] + [11] * 9
        for col_idx, width in enumerate(col_widths):
            ws.set_column(col_idx, col_idx, width)

        ws.set_row(0, 32)
        ws.set_row(1, 22)
        ws.set_row(2, 8)
        ws.set_row(3, 24)

        ws.merge_range(0, 0, 0, 15, "CRM PIPELINE EXECUTIVE SUMMARY", formats["banner"])
        subtitle = (
            f"Company: {metadata['company_name']}   |   "
            f"Exported: {metadata['exported_at']}   |   "
            f"By: {metadata['exported_by']}   |   "
            f"Filters: {metadata['filter_summary']}"
        )
        ws.merge_range(1, 0, 1, 15, subtitle, formats["subtitle"])

        # Section 1: KPI Cards (rows 3..7)
        ws.merge_range(3, 0, 3, 5, "1. KEY PIPELINE KPIs", formats["section"])
        ws.set_row(4, 20)
        ws.set_row(5, 28)
        ws.set_row(6, 20)
        ws.set_row(7, 28)
        ws.set_row(8, 10)

        total_count = len(rows)
        open_count = sum(1 for r in rows if r["status"] == "Open")
        won_count = sum(1 for r in rows if r["status"] == "Won")
        lost_count = sum(1 for r in rows if r["status"] == "Lost")
        total_amount = sum(r["amount"] for r in rows)
        open_amount = sum(r["amount"] for r in rows if r["status"] == "Open")
        won_amount = sum(r["amount"] for r in rows if r["status"] == "Won")
        lost_amount = sum(r["amount"] for r in rows if r["status"] == "Lost")
        win_rate = (won_count / total_count) if total_count else 0.0
        avg_deal = (total_amount / total_count) if total_count else 0.0
        avg_won = (won_amount / won_count) if won_count else 0.0

        row1_labels = ["Total Deals", "Open Deals", "Won Deals", "Lost Deals", "Win Rate", "Avg Deal Size"]
        row2_labels = ["Total Pipeline", "Open Pipeline", "Won Revenue", "Lost Amount", "Avg Won Deal", "Currency"]
        for c, label in enumerate(row1_labels):
            ws.write_string(4, c, label, formats["kpi_label"])
        for c, label in enumerate(row2_labels):
            ws.write_string(6, c, label, formats["kpi_label"])

        d_sheet = f"'{self.DETAIL_SHEET}'"
        detail_bounds = (5, 4 + total_count) if total_count else (None, None)
        start_xl, end_xl = detail_bounds

        if total_count:
            ws.write_formula(5, 0, f"=COUNTA({d_sheet}!B{start_xl}:B{end_xl})", formats["kpi_int"], total_count)
            ws.write_formula(5, 1, f'=COUNTIF({d_sheet}!D{start_xl}:D{end_xl},"Open")', formats["kpi_int"], open_count)
            ws.write_formula(5, 2, f'=COUNTIF({d_sheet}!D{start_xl}:D{end_xl},"Won")', formats["kpi_int"], won_count)
            ws.write_formula(5, 3, f'=COUNTIF({d_sheet}!D{start_xl}:D{end_xl},"Lost")', formats["kpi_int"], lost_count)
            ws.write_formula(5, 4, "=IFERROR(C6/A6,0)", formats["kpi_pct"], win_rate)
            ws.write_formula(5, 5, "=IFERROR(A8/A6,0)", formats["kpi_money"], avg_deal)

            ws.write_formula(7, 0, f"=SUM({d_sheet}!G{start_xl}:G{end_xl})", formats["kpi_money"], total_amount)
            ws.write_formula(7, 1, f'=SUMIF({d_sheet}!D{start_xl}:D{end_xl},"Open",{d_sheet}!G{start_xl}:G{end_xl})', formats["kpi_money"], open_amount)
            ws.write_formula(7, 2, f'=SUMIF({d_sheet}!D{start_xl}:D{end_xl},"Won",{d_sheet}!G{start_xl}:G{end_xl})', formats["kpi_money"], won_amount)
            ws.write_formula(7, 3, f'=SUMIF({d_sheet}!D{start_xl}:D{end_xl},"Lost",{d_sheet}!G{start_xl}:G{end_xl})', formats["kpi_money"], lost_amount)
            ws.write_formula(7, 4, "=IFERROR(C8/C6,0)", formats["kpi_money"], avg_won)
        else:
            for c, val in enumerate([0, 0, 0, 0]):
                ws.write_number(5, c, val, formats["kpi_int"])
            ws.write_number(5, 4, 0.0, formats["kpi_pct"])
            ws.write_number(5, 5, 0.0, formats["kpi_money"])
            for c in range(5):
                ws.write_number(7, c, 0.0, formats["kpi_money"])

        ws.write_string(7, 5, metadata["currency_name"], formats["kpi_text"])

        # Breakdown Tables (Left side, starting row 9)
        stage_items = self._aggregate_dimension(rows, lambda r: (r["stage"], r["stage_seq"]), sort_mode="stage_seq")
        team_items = self._aggregate_dimension(rows, lambda r: (r["team"], 0), sort_mode="amount_desc")
        owner_items = self._aggregate_dimension(rows, lambda r: (r["owner"], 0), sort_mode="amount_desc")
        source_items = self._aggregate_dimension(rows, lambda r: (r["source"], 0), sort_mode="amount_desc")
        event_items = self._aggregate_dimension(rows, lambda r: (r["event"], 0), sort_mode="amount_desc", blank_label="(No Event)")
        # Place "(No Event)" last in event table so SUM(named rows) range is contiguous
        event_items.sort(key=lambda item: (1 if item["label"] == "(No Event)" else 0, -item["amount"], -item["count"], item["label"]))

        chart_ranges = {}
        cur_row = 9
        cur_row, s_start, s_end = self._write_breakdown_table(
            ws, formats, cur_row, "2. BREAKDOWN BY STAGE", "Stage", stage_items, "C", detail_bounds
        )
        chart_ranges["stage"] = (s_start, s_end)

        cur_row, _t_start, _t_end = self._write_breakdown_table(
            ws, formats, cur_row, "3. BREAKDOWN BY SALES TEAM", "Sales Team", team_items, "F", detail_bounds
        )

        cur_row, o_start, o_end = self._write_breakdown_table(
            ws, formats, cur_row, "4. BREAKDOWN BY OWNER", "Owner", owner_items, "E", detail_bounds
        )
        chart_ranges["owner"] = (o_start, o_end)

        cur_row, src_start, src_end = self._write_breakdown_table(
            ws, formats, cur_row, "5. BREAKDOWN BY SOURCE", "Source", source_items, "H", detail_bounds
        )
        chart_ranges["source"] = (src_start, src_end)

        self._write_breakdown_table(
            ws, formats, cur_row, "6. BREAKDOWN BY EVENT", "Event", event_items, "I", detail_bounds, is_event_table=True
        )

        if total_count > 0:
            self._add_summary_charts(workbook, ws, chart_ranges)

    # ------------------------------------------------------------------
    # Public generation entrypoint
    # ------------------------------------------------------------------

    @api.model
    def generate_pipeline_xlsx(self, leads, filter_summary="", include_summary=True, currency=None):
        """Build an XLSX workbook from crm.lead records and return raw bytes."""
        self._check_manager_access()
        user_tz = self._get_user_timezone()
        currency = currency or self.env.company.currency_id
        currency_fmt = self._currency_num_format(currency)

        now_local = datetime.now(pytz.UTC).astimezone(user_tz)
        metadata = {
            "company_name": self.env.company.name or "Company",
            "exported_at": now_local.strftime("%Y-%m-%d %H:%M"),
            "exported_by": self.env.user.name or self.env.user.login,
            "filter_summary": filter_summary or "All Pipeline Opportunities",
            "currency_name": currency.name if currency else "VND",
        }

        rows = self._prepare_rows(leads, user_tz)

        output = io.BytesIO()
        workbook = xlsxwriter.Workbook(output, {"in_memory": True, "default_date_format": "yyyy-mm-dd"})
        formats = self._build_formats(workbook, currency_fmt)

        if include_summary:
            summary_ws = workbook.add_worksheet(self.SUMMARY_SHEET)
            detail_ws = workbook.add_worksheet(self.DETAIL_SHEET)
            self._write_summary_sheet(workbook, summary_ws, formats, rows, metadata)
            self._write_detail_sheet(detail_ws, formats, rows, metadata)
        else:
            detail_ws = workbook.add_worksheet(self.DETAIL_SHEET)
            self._write_detail_sheet(detail_ws, formats, rows, metadata)

        workbook.close()
        return output.getvalue()
