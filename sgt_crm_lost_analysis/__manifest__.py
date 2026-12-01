{
    "name": "SGT CRM Lost Deal Analysis",
    "version": "19.0.1.0.0",
    "category": "Sales/CRM",
    "summary": "Lost Deal Analysis, AI/Keyword Classification, Competitor Tracking, and Analytics Dashboard",
    "author": "SGT",
    "depends": ["crm", "web", "sales_team", "utm"],
    "data": [
        "security/ir.model.access.csv",
        "data/crm_lost_category_data.xml",
        "views/crm_competitor_views.xml",
        "views/crm_lost_category_views.xml",
        "views/crm_lead_lost_wizard_views.xml",
        "views/crm_lead_views.xml",
        "views/res_config_settings_views.xml",
        "views/crm_lost_analysis_menus.xml",
    ],
    "assets": {
        "web.assets_backend": [
            "sgt_crm_lost_analysis/static/src/js/lost_analysis_dashboard.js",
            "sgt_crm_lost_analysis/static/src/xml/lost_analysis_dashboard.xml",
            "sgt_crm_lost_analysis/static/src/scss/lost_analysis_dashboard.scss",
        ],
    },
    "application": False,
    "installable": True,
    "license": "LGPL-3",
}
