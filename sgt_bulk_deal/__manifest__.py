{
    "name": "SGT Bulk Deal",
    "version": "1.0",
    "summary": "Create CRM Deals in bulk from Contacts",
    "category": "CRM",
    "author": "SGT",
    "license": "LGPL-3",

    "depends": [
        "base",
        "contacts",
        "crm",
        "utm",
        "sgt_contact_sync",
    ],

    "data": [
        "security/ir.model.access.csv",
        "views/bulk_deal_wizard_views.xml",
    ],

    "installable": True,
    "application": False,
}