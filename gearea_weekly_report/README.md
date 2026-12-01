# GEAREA Weekly Report for Odoo 19

This addon contains Python models and must be installed by a server maintainer:
place the `gearea_weekly_report` directory in an Odoo addons path, restart
Odoo, update the Apps list, and install **GEAREA Weekly Report**. Do not use
**Apps → Import Module** for this addon: ZIP import does not load custom Python
models. The only declared dependency is `crm`.

Open **GEAREA Reports → Weekly Reports**, select Start Date and End Date, and
choose **Generate PDF**. The module reads `crm.lead` as the current user; it does
not create or change CRM records and does not use `sudo()`.

The PDF header uses the Saigon Trade logo extracted from the supplied report
template (`static/img/saigon_trade_logo.png`).
The upper-right line shows Ho Chi Minh City and the PDF generation date.
The template's blank Customer ID line is omitted because this report covers
multiple deals rather than one customer.

The matchmaking KPI and section II use CRM opportunities with current
`won_status = won`, filtered by `create_date`. Each Won opportunity is counted
once. Section II lists currently Won deals created during the selected dates;
monthly and cumulative KPI totals use the same creation-date filter. If
`won_status` is absent, the MM KPI shows `?` and section II names the missing
field instead of presenting a false zero.
The previous build filtered Won deals by `date_closed`, which could include
deals created before the selected dashboard period.
Client / Company Name is the opportunity name (`name`), Contact Person is
`contact_name`, and Information contains the deal's phone, mobile, and email.
Group Link comes from the form's Link Zalo Group field (`x_url_zalo_group`).
Image is the newest PNG, JPEG, or GIF attached to a chatter Log note
(`mail.message`, subtype `mail.mt_note`) on that deal. If a newer Log note has
no image, the addon checks older Log notes until it finds the newest attached
image. Missing optional details render as `-`.

Published Facebook Posts and Approved Facebook Posts show `?` as requested.
Leads Collected counts CRM opportunities with the `POOL GEAREA` tag.
Inquired Clients / Leads counts **all** opportunities whose **current** CRM
stage is `2.Connected`, without a tag filter. The plain `Connected` stage is
used only if `2.Connected` does not exist. All three CRM KPIs use the same
`create_date` windows: selected dates, month-to-date through the end date, and
all records created through the end date. Date boundaries use the Odoo user's
timezone, falling back to Asia/Ho_Chi_Minh when no timezone is configured,
then convert to UTC for CRM datetime comparisons.
Archived and lost opportunities are included, matching the dashboard's enabled
"Tính cả deal Lost/lưu trữ" option. If the tag or Connected stage is absent,
the relevant KPI shows `?` with a note instead of a false zero.

The demo exposes the Deal Dashboard client action and its `gearea.deal.dashboard`
model, but its source methods were not available in this workspace. This addon
does not call an unverified dashboard method. The CRM tag, stage, and Won status
were checked in the demo UI. In the 01/10/2026–20/10/2026 dashboard view,
633 new deals divide into 4 Won, 431 Lost, and 198 open; the current
`2.Connected` stage has 9 deals, and the `POOL GEAREA` tag has 0 newly created
deals. In the 01/01/2026–20/10/2026 view, the same dashboard shows 57 Won,
924 in `2.Connected`, and 7 created with `POOL GEAREA`. These observations
support filtering current statuses by deal creation date. The previous PDF
showed 11 Connected and 5 MM for the selected October period because it used
stage-entry and close dates; its cumulative totals were 924 and 57. The same
deal's chatter Log notes were checked for image attachments.

No automated tests or deployment are included. Validate the PDF in the demo
environment after installation.

## If the wizard model returns 404

`KeyError: 'gearea.weekly.report.wizard'` means the running Odoo process has
not loaded the Python package, even if its menu and XML view are present in
the database. Verify that the running server/container sees
`/mnt/extra-addons/gearea_weekly_report/__init__.py` and that its `addons_path`
contains `/mnt/extra-addons`. Restart the Odoo process/container, then upgrade
this addon from Apps. If the addon was installed through **Import Module** ZIP,
uninstall that imported copy and install it from the server addons directory;
ZIP import only supports importable data modules, not this Python addon.
