{
    "name": "SGT HubSpot Deal Sync",
    "version": "19.0.1.0.0",
    "summary": "Sync Odoo CRM Deals to HubSpot",
    "category": "Sales/CRM",
    "author": "SGT",
    "depends": ["crm"],
    "data": [
        "views/crm_lead_views.xml",
        "data/ir_cron.xml",
    ],
    "installable": True,
    "application": False,
    "license": "LGPL-3",
}