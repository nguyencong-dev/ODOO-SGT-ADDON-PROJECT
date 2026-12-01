# -*- coding: utf-8 -*-
{
    "name": "SGT CRM Pipeline Excel Export",
    "version": "19.0.1.0.0",
    "category": "Sales/CRM",
    "summary": "Export CRM Pipeline to styled XLSX with Summary sheet, KPIs, and native Excel charts",
    "description": """
SGT CRM Pipeline Excel Export
=============================
Allows Sales Managers to export CRM Pipeline opportunities (crm.lead) to XLSX:
* Export directly from CRM Pipeline (Kanban / List) preserving active search filters or selected records
* Export via dedicated Wizard with filters: Time Range, Sales Team, Stage, Owner, Source, Event, and Status
* Professionally formatted 'Pipeline Detail' sheet with header styling, zebra rows, auto-filter, freeze panes, and Total Revenue row
* Executive 'Summary' sheet with KPI cards, Stage/Team/Owner/Source/Event breakdown tables, live Excel formulas, and native Excel charts
    """,
    "author": "SGT",
    "website": "https://sgt.vn",
    "license": "LGPL-3",
    "depends": [
        "crm",
        "sales_team",
        "utm",
        "web",
    ],
    "external_dependencies": {
        "python": ["xlsxwriter"],
    },
    "data": [
        "security/ir.model.access.csv",
        "views/crm_pipeline_export_wizard_views.xml",
    ],
    "assets": {
        "web.assets_backend": [
            "sgt_crm_pipeline_export/static/src/views/pipeline_export_button.js",
            "sgt_crm_pipeline_export/static/src/views/pipeline_export_button.xml",
        ],
    },
    "application": False,
    "installable": True,
    "auto_install": False,
}
