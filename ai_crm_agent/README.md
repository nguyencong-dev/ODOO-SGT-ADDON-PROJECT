# AI CRM Lead Generator (`ai_crm_agent`)

Odoo 19 addon integrating a LangGraph hybrid agentic workflow to crawl public company websites, extract structured B2B company data using configurable templates, support human-in-the-loop verification with duplicate detection, and create CRM Leads/Opportunities idempotently.

---

## Architecture Overview

1. **Dynamic Extraction Templates (`ai.extraction.template`, `ai.extraction.field`)**:
   - Managers customize extracted fields, data types, validation rules, research priorities, and allowlisted `crm.lead` mappings without editing code.
   - Generates strict JSON Schemas and immutable per-job template snapshots.
   - Ships with two built-in templates:
     - **Full CRM Lead Profile** (`full_crm_lead_profile`, 27 fields): Maps Company, Contact Person (`x_salutation`, `x_firstname`, `x_lastname`, `contact_name`, `function`, `mobile`, `email_from`, `phone`), Address, Industry/Business Role (`x_fb_industry`, `x_type_contact`), Product details (`x_product_category`, `x_product_details`), CRM Tags (`tag_ids`), Social channels (`x_url_fb_profile`, `x_url_zalo_group`, `x_url_whatsapp_group`), Tax ID, LinkedIn, and formatted Notes (`description`).
     - **General Company Information** (`general_company_info`, 20 fields): Compact B2B company profile template.
2. **Secure Website Crawler (`CrawlerService`)**:
   - SSRF protection blocking localhost, private IPv4/IPv6 ranges, link-local, CGNAT, and cloud metadata endpoints.
   - Thread-local DNS resolution pinning prevents DNS rebinding attacks.
   - Validates every HTTP redirect hop, enforces `robots.txt`, caps response sizes and character budgets, and extracts cleaned text, footer contacts, metadata, JSON-LD, and social URLs (Facebook, LinkedIn, Zalo, WhatsApp).
   - Optional Playwright dynamic rendering fallback when `Enable Dynamic Website Crawling` is enabled and `playwright` is installed in the Python environment.
3. **Hybrid LangGraph Workflow & Bounded Research Subgraph**:
   - Deterministic main workflow (`validate_url -> initial_crawl -> clean_content -> extract_data -> normalize_data -> validate_data`) routes to a bounded `ResearchAgent` subgraph only when required/high-priority information is missing and budget remains.
   - Controlled `ToolExecutionService` enforces a strict read-only tool allowlist (`discover_links`, `fetch_page`, `search_sitemap`, `search_page_content`, `extract_metadata`, `extract_structured_data`, `extract_contact_info`) and shared `ResourceBudget` limits across iterations and retries.
   - Backend independently grounds LLM evidence quotes against collected page content.
4. **Asynchronous Cron Queue & Safe State Management (`ai.extraction.job`)**:
   - Uses native Odoo `ir.cron._trigger()` queue (no external Redis/Celery or OCA `queue_job` required) with concurrent job capping, isolated DB progress persistence, stale-job recovery, cooperative cancellation, exponential backoff retries on transient failures, and configurable content retention cleanup.
5. **CRM Integration & Duplicate Detection (`CRMService`, `crm.lead`)**:
   - Checks accessible company-scoped duplicates across domain, tax code, email, phone/mobile, and normalized/fuzzy company names.
   - Row-level locking (`SELECT FOR UPDATE`) and a unique DB constraint on `crm_lead.ai_extraction_job_id` guarantee idempotent single-Lead creation strictly after human confirmation.
   - Respects CRM permissions (`check_access("create")`, never bypasses via `sudo()`), supports configuring target creation type (`Lead` vs `Opportunity (Pipeline)`), and automatically attributes `"Website"` UTM source when present.
6. **OWL UI**:
   - **CRM -> AI Lead Generator -> Generate Lead**: URL submission, real-time progress polling, dynamic review form with evidence citations, duplicate warnings, and CRM Lead/Opportunity creation.
   - **CRM -> AI Lead Generator -> Extraction History**: Full list/form views of jobs, visited pages, sources, tool calls, retries, and metrics.
   - **CRM -> AI Lead Generator -> Dashboard**: Operational KPIs, token consumption, and estimated AI cost.

---

## Requirements & Installation Guide

- **Odoo**: 19.0 (`base`, `base_setup`, `web`, `crm`, `mail`)
- **Python**: 3.12+
- **Required Python Packages** (`addons/ai_crm_agent/requirements.txt`):
  - `requests`, `beautifulsoup4`, `trafilatura`, `pydantic`, `langgraph`, `langchain-core`, `langchain-openai`
- **Optional Python Packages** (only if enabling dynamic JS rendering):
  - `playwright` (plus Chromium binary)

### Deployment Steps
1. Build/install Python dependencies inside your Odoo image (`pip install -r addons/ai_crm_agent/requirements.txt` — pre-configured in root `Dockerfile`).
2. Mount `addons/ai_crm_agent` in Odoo's `addons_path` and restart Odoo.
3. Update the Apps List (**Apps -> Update Apps List**) and install **AI CRM Lead Generator** (`ai_crm_agent`), or run via CLI:
   ```bash
   odoo -c /etc/odoo/odoo.conf -d <db_name> -i ai_crm_agent --http-port=8099 --stop-after-init
   ```
4. Assign user access groups in **Settings -> Users & Companies -> Users**:
   - `AI CRM Agent / User`: Run Lead Generator, review results, view own jobs, create CRM Leads (must also hold standard Odoo Sales/CRM permissions to create Leads).
   - `AI CRM Agent / Manager`: Manage Extraction Templates, view all company jobs.
   - `AI CRM Agent / Administrator`: Configure AI Provider, API Key, and resource/security limits.

---

## Administrator Configuration Guide

Navigate to **CRM -> Configuration -> AI CRM -> AI Settings**:
- **LLM Provider & Credentials**:
  - **AI Provider / Model**: e.g. `gpt-4o-mini` (OpenAI) or an OpenAI-compatible endpoint such as Gemini (`gemini-3.5-flash-lite` with Base URL `https://generativelanguage.googleapis.com/v1beta/openai/`).
  - **API Base URL**: Optional HTTPS endpoint (SSRF-validated). Leave blank for `api.openai.com`.
  - **Set / Replace API Key**: Write-only server-side storage (`ir.config_parameter`), never sent back to browser views/logs. Alternatively leave blank and point **API Key Env Variable** to an environment variable such as `OPENAI_API_KEY`.
- **Agent Workflow Options**:
  - **Enable Research Agent**: Toggles multi-step `ResearchAgent` subgraph when initial crawl misses required/high-priority fields.
  - **Enable Dynamic Website Crawling**: Enables optional Playwright fallback for client-rendered SPA pages (only when `playwright` is installed).
  - **Allow External Domains**: Disabled by default for domain isolation.
  - **Default CRM Record Type**: Choose **Lead** (default) or **Opportunity (Pipeline)** if your CRM hides the Leads menu and operates directly on Pipeline stages.
- **Resource & Crawler Limits**:
  - Configure hard bounds for `Max Crawl Pages`, `Initial Crawl Pages`, `Max Tool Calls`, `Max Research Iterations`, `Max LLM Requests`, `Max Input/Output Tokens`, `Max Job Duration`, `Max Concurrent Jobs`, HTTP timeouts, response size limit, and `Content Retention (days)`.

---

## End-User Guide (Sales Team)

1. **Generate Lead (`CRM -> AI Lead Generator -> Generate Lead`)**:
   - Enter a public company website URL (e.g. `https://example.com`).
   - Select an **Extraction Template** (`Full CRM Lead Profile` is selected by default).
   - Click **Analyze Website**.
2. **Track Live Progress**:
   - Monitor job status, crawled pages, tool calls, research iterations, and missing fields while background cron workers run the LangGraph workflow.
   - Click **Cancel Job** at any time to stop safely.
3. **Human Review & Verification**:
   - Inspect each extracted field alongside its verification badge (**Verified** / **Unverified** / **Conflict** / **Missing**), source URL, and supporting quote.
   - Edit or fill missing values directly in the form and click **Save Review** to persist changes and refresh validation/duplicate checks.
   - Review any **Potential Duplicate CRM Lead(s) Detected** banner (click **Open Lead** to inspect existing records).
4. **Create CRM Lead**:
   - Click **Create CRM Lead** (or confirm creation if overriding a duplicate warning).
   - Use **Open Lead** to jump straight to the created CRM Lead/Opportunity. Each job creates at most one CRM record.
5. **Extraction History & Dashboard**:
   - Open **Extraction History** to review past jobs, inspect crawled pages/evidence/tool logs, retry failed transient jobs (`Retry Job`), or reopen an active review.
   - Open **Dashboard** for throughput KPIs, token consumption, and estimated cost.

---

## Manager Guide (Customizing Extraction Templates)

Navigate to **CRM -> Configuration -> AI CRM -> Extraction Templates**:
1. Open an existing template (or click **Duplicate Template** / **New**) to define fields tailored to your business workflow.
2. For each field in **Extraction Fields**:
   - Set unique snake_case `Key`, display `Label`, `Data Type` (`string`, `text`, `integer`, `float`, `boolean`, `email`, `phone`, `url`, `list`), `Required`, and `Research Priority` (`high`, `normal`, `low`).
   - Add clear `Extraction Instruction` guidance for the LLM and optional JSON `Validation Rule` constraints (`max_length`, `min_length`, `min`, `max`, `allowed_values`, `regex`).
   - Choose an allowlisted `CRM Target Field` on `crm.lead` (compatible types are enforced automatically).
3. Check the **JSON Schema Preview** tab to inspect the exact schema sent to the LLM. Active running jobs remain isolated on their initial snapshot and are never disrupted by template edits.

---

## Running Automated Tests

All tests use deterministic HTTP fixtures and mocked LLMs (no live API key or internet access required):

```bash
odoo -c /etc/odoo/odoo.conf -d ai_crm_test -i ai_crm_agent --http-port=8099 --without-demo=True --test-enable --test-tags /ai_crm_agent --stop-after-init --log-level=test
```
