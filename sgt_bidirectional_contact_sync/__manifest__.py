{
    "name": "SGT Bidirectional Contact Sync",
    "version": "19.0.1.0.0",
    "summary": "Bidirectional Contact Sync between HubSpot and Odoo",
    "description": """
        Bidirectional Contact Synchronization:
        - Sync state tracking
        - External ID mapping
        - Conflict detection storage
        - Conflict resolution workflow
    """,
    "author": "SGT",
    "category": "CRM",
    "depends": [
        "base",
        "contacts",
    ],
    "data": [
        "security/ir.model.access.csv",
        "views/sync_conflict_views.xml",
    ],
    "installable": True,
    "application": True,
    "license": "LGPL-3",
}