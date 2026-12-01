# -*- coding: utf-8 -*-
{
    "name": "SGT Sales Pipeline Aging Report",
    "version": "19.0.1.0.0",
    "category": "Sales/CRM",
    "summary": "Phát hiện Deal nằm quá lâu tại một stage trong Sales Pipeline",
    "description": """
Sales Pipeline Aging Report & Alert System
==========================================
* Cấu hình số ngày tối đa cho phép ở từng Stage (crm.stage)
* Theo dõi thời điểm vào Stage (entered_stage_date) và tính số ngày lưu (age_days)
* Đánh dấu và tô màu cảnh báo Deal quá hạn (is_stage_exceeded, aging_status)
* Báo cáo phân tích Pipeline Aging theo Stage, Salesperson, Doanh thu kỳ vọng (List, Pivot, Graph)
* Cấu hình SMTP trực tiếp trong Settings và kiểm tra kết nối / gửi thử ngay
* Scheduled Action tự động cập nhật Aging hàng ngày
* Scheduled Action tự động gửi Activity và Email cảnh báo cho Sales Manager khi Deal bị kẹt
    """,
    "author": "SGT",
    "depends": ["crm", "mail", "base_setup"],
    "data": [
        "data/mail_template_data.xml",
        "data/ir_cron_data.xml",
        "views/crm_stage_views.xml",
        "views/crm_lead_views.xml",
        "views/crm_pipeline_aging_report_views.xml",
        "views/res_config_settings_views.xml",
    ],
    "post_init_hook": "post_init_hook",
    "installable": True,
    "application": False,
    "license": "LGPL-3",
}
