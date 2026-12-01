{
    "name": "SGT Deal Sync",
    "version": "1.0",
    "summary": "Sync CRM Deals from Odoo1 to Odoo2",
    "category": "CRM",
    "author": "SGT",
    "license": "LGPL-3",

    "depends": [
        "base",
        "crm",
        "utm",
        "sgt_contact_sync",
    ],

    "data": [
        "views/crm_lead_views.xml",
    ],

    "installable": True,
    "application": False,
}