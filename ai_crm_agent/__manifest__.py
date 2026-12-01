# -*- coding: utf-8 -*-
{
    "name": "AI CRM Lead Generator",
    "version": "19.0.1.1.0",
    "category": "Sales/CRM",
    "summary": "AI Agent for automated company research and CRM Lead generation from websites",
    "description": """
AI CRM Lead Generator
=====================
* Configurable AI provider, model, and bounded resource limits
* Dynamic Extraction Templates and JSON Schema generation
* Secure Website Crawler with SSRF and DNS-rebinding protection
* LangGraph Hybrid Agentic Workflow with bounded Research Agent subgraph
* Human-in-the-loop review, duplicate detection, and idempotent CRM Lead creation
    """,
    "author": "Internal",
    "license": "LGPL-3",
    "depends": [
        "base",
        "base_setup",
        "web",
        "crm",
        "mail",
    ],
    "data": [
        "security/security.xml",
        "security/record_rules.xml",
        "security/ir.model.access.csv",
        "data/sequence_data.xml",
        "data/extraction_template_data.xml",
        "data/cron_data.xml",
        "views/extraction_template_views.xml",
        "views/extraction_job_views.xml",
        "views/crm_lead_views.xml",
        "views/res_config_settings_views.xml",
        "views/menus.xml",
    ],
    "assets": {
        "web.assets_backend": [
            "ai_crm_agent/static/src/scss/ai_crm_agent.scss",
            "ai_crm_agent/static/src/services/extraction_api.js",
            "ai_crm_agent/static/src/components/dynamic_field/dynamic_field.js",
            "ai_crm_agent/static/src/components/dynamic_field/dynamic_field.xml",
            "ai_crm_agent/static/src/components/extraction_progress/extraction_progress.js",
            "ai_crm_agent/static/src/components/extraction_progress/extraction_progress.xml",
            "ai_crm_agent/static/src/components/extraction_result/extraction_result.js",
            "ai_crm_agent/static/src/components/extraction_result/extraction_result.xml",
            "ai_crm_agent/static/src/components/lead_generator/lead_generator.js",
            "ai_crm_agent/static/src/components/lead_generator/lead_generator.xml",
            "ai_crm_agent/static/src/components/dashboard/ai_crm_dashboard.js",
            "ai_crm_agent/static/src/components/dashboard/ai_crm_dashboard.xml",
        ],
    },
    "installable": True,
    "application": False,
    "auto_install": False,
}
