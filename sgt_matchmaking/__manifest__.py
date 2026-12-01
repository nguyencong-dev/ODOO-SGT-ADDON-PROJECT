{
    "name": "SGT Match Making",
    "version": "19.0.1.0.0",
    "category": "Sales",
    "summary": "Business matchmaking between contacts",
    "author": "SGT",
    "depends": ["contacts"],
    "data": [
        "security/ir.model.access.csv",
        "data/mm_stage_data.xml",
        "views/mm_lead_views.xml",
        "views/res_partner_views.xml",
    ],
    "application": True,
    "installable": True,
    "license": "LGPL-3",
}