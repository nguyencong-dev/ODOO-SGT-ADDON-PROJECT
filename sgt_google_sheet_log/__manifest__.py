{
    "name": "SGT Google Sheet Deal Log",
    "version": "1.0",
    "summary": "Log CRM Deals created from Bulk Deal Wizard to Google Sheets",
    "category": "CRM",
    "author": "SGT",
    "license": "LGPL-3",

    "depends": [
        "base",
        "crm",
        "sgt_bulk_deal",
    ],

    "data": [],

    "external_dependencies": {
        "python": [
            "google.oauth2",
            "googleapiclient",
        ],
    },

    "installable": True,
    "application": False,
}