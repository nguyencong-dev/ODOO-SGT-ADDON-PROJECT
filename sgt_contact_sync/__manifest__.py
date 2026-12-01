{
    "name": "SGT Contact Sync",
    "version": "1.0.0",
    "summary": "Sync contacts from Odoo1 to Odoo2",
    "category": "CRM",
    "author": "SGT",
    "license": "LGPL-3",
    "depends": [
        "base",
        "crm",
    ],
    "data": [
    "security/ir.model.access.csv",
    "views/remote_odoo_views.xml",
    "views/crm_lead_views.xml",
    ],
    "installable": True,
    "application": False,
}