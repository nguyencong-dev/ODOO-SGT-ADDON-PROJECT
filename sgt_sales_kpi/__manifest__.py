# -*- coding: utf-8 -*-
{
    "name": "SGT Sales KPI Management",
    "version": "19.0.1.0.0",
    "category": "Sales/CRM",
    "summary": "Quản lý mục tiêu doanh số KPI Sales theo tháng, so sánh thực tế, dự báo và xếp hạng",
    "description": """
        Addon Quản lý KPI Sales theo tháng:
        - Thiết lập mục tiêu doanh số và số deal theo từng tháng cho nhân viên/phòng ban.
        - Tự động đồng bộ số liệu thực tế từ sale.order và crm.lead.
        - Phân quyền chi tiết: Salesperson chỉ xem cá nhân, Manager quản trị toàn đội ngũ.
        - Đầy đủ giao diện: List (progress bar, decoration cảnh báo), Form, Kanban, Pivot, Graph.
        - Dự báo doanh số cuối tháng (Run-rate & Pipeline) và Bảng xếp hạng nhân viên (Leaderboard).
        - Cảnh báo tự động khi nhân viên có nguy cơ chậm tiến độ chỉ tiêu.
    """,
    "author": "SGT",
    "website": "https://sgt.vn",
    "license": "LGPL-3",
    "depends": [
        "base",
        "mail",
        "sale",
        "crm",
    ],
    "data": [
        "security/sales_kpi_security.xml",
        "security/ir.model.access.csv",
        "data/ir_cron_data.xml",
        "data/mail_template_data.xml",
        "views/sales_kpi_views.xml",
        "views/sales_kpi_pivot_views.xml",
        "views/crm_team_views.xml",
        "views/res_users_views.xml",
        "views/sales_kpi_menu.xml",
    ],
    "application": True,
    "installable": True,
    "auto_install": False,
}

