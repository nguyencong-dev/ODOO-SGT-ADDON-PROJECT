{
    "name": "SGT CRM Analytics",
    "version": "19.0.1.0.0",
    "category": "Sales/CRM",
    "summary": "CRM Sales Analytics Dashboard using OWL",
    "author": "SGT",
    "depends": ["crm", "web"],
    "data": [
        "security/ir.model.access.csv",
        "views/dashboard_views.xml",
        "report/crm_dashboard_report.xml",
    ],
    "assets": {
        "web.assets_backend": [
            "sgt_crm_analytics/static/src/js/crm_dashboard.js",
            "sgt_crm_analytics/static/src/xml/crm_dashboard.xml",
            "sgt_crm_analytics/static/src/scss/crm_dashboard.scss",
        ],
    },
    "application": True,
    "installable": True,
    "license": "LGPL-3",
}