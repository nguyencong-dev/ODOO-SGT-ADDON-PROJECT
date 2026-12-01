{
    "name": "SGT Matchmaking Scoring",
    "version": "19.0.1.0.0",
    "category": "Sales",
    "summary": "Recommend matching companies using Contact attributes",
    "author": "SGT",
    "depends": [
        "contacts",
        "sgt_matchmaking",
    ],
    "data": [
        "security/ir.model.access.csv",
        "views/recommendation_views.xml",
        "views/res_partner_views.xml",
    ],
    "application": False,
    "installable": True,
    "license": "LGPL-3",
}