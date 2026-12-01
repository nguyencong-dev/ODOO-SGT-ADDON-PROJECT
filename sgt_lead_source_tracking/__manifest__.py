# -*- coding: utf-8 -*-
{
    "name": "SGT Lead Source & Campaign Tracking",
    "version": "19.0.1.0.0",
    "category": "Sales/CRM",
    "summary": "Theo dõi nguồn khách hàng (Facebook, TikTok, Website, Event, HubSpot, Referral) và tính CAC/ROI",
    "description": """
        Addon Theo dõi Nguồn khách hàng & Hiệu quả Chiến dịch Tiếp thị:
        ---------------------------------------------------------------
        - Theo dõi chi tiết đa nguồn: Facebook, TikTok, Website, Event, HubSpot, Referral.
        - Quản lý chi phí chiến dịch (Campaign Cost) và ngân sách (Budget).
        - Tự động tính toán các chỉ số kinh doanh then chốt:
            + Total Leads, Won Deals, Lost Deals.
            + Tỷ lệ chuyển đổi thành công (Conversion Rate %).
            + Chi phí sở hữu khách hàng: CAC (Customer Acquisition Cost).
            + Chi phí trên mỗi tiềm năng: CPL (Cost per Lead).
            + Tỷ suất sinh lời: ROI (Return on Investment %).
        - Báo cáo phân tích đa chiều Pivot & Graph theo Nguồn, Chiến dịch, Sự kiện, Salesperson, Tháng.
    """,
    "author": "SGT",
    "website": "https://sgt.vn",
    "license": "LGPL-3",
    "depends": [
        "base",
        "crm",
        "utm",
        "sale_crm",
    ],
    "data": [
        "security/lead_source_security.xml",
        "security/ir.model.access.csv",
        "data/utm_source_data.xml",
        "views/crm_lead_views.xml",
        "views/utm_campaign_views.xml",
        "views/lead_source_report_views.xml",
        "views/lead_source_menu_views.xml",
    ],
    "application": True,
    "installable": True,
    "auto_install": False,
}
