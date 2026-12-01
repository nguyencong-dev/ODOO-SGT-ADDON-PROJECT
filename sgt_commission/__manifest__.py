# -*- coding: utf-8 -*-
{
    "name": "SGT Sales Commission Management",
    "version": "19.0.1.0.0",
    "category": "Sales/CRM",
    "summary": "Tính hoa hồng Sales tự động dựa trên Deal Won hoặc Hóa đơn đã thanh toán",
    "description": """
        Addon Quản lý và Tính hoa hồng Sales tự động:
        =============================================
        - Tự động sinh hoa hồng khi Deal CRM chuyển sang Won hoặc Hóa đơn (Invoice) chuyển sang Đã thanh toán (Paid).
        - Rule Engine linh hoạt: Thiết lập tỷ lệ theo Doanh số (Tiers bậc thang), theo Sản phẩm / Nhóm sản phẩm, hoặc theo Đội ngũ / Nhân viên.
        - Cơ chế chống tính trùng (Anti-duplication) tuyệt đối khi chuyển deal hoặc cập nhật hóa đơn nhiều lần.
        - Quản lý vòng đời hoa hồng: Dự thảo (Draft) -> Đã duyệt (Approved) -> Đã chi trả (Paid) -> Hủy (Cancel).
        - Quản lý đợt chi trả hoa hồng (Commission Settlements) hàng loạt theo tháng/kỳ.
        - Hệ thống báo cáo phân tích đa chiều Pivot / Graph theo Salesperson, Team, Tháng.
        - Tích hợp thông minh với CRM Lead, Sale Order, Account Move và User.
    """,
    "author": "SGT",
    "website": "https://sgt.vn",
    "license": "LGPL-3",
    "depends": [
        "base",
        "mail",
        "crm",
        "sale",
        "account",
    ],
    "data": [
        "security/commission_security.xml",
        "security/ir.model.access.csv",
        "data/ir_sequence_data.xml",
        "views/commission_plan_views.xml",
        "views/commission_record_views.xml",
        "views/commission_settlement_views.xml",
        "views/commission_report_views.xml",
        "views/crm_lead_views.xml",
        "views/account_move_views.xml",
        "views/res_users_views.xml",
        "views/commission_menu.xml",
    ],
    "application": True,
    "installable": True,
    "auto_install": False,
}

