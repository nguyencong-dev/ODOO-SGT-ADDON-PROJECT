# -*- coding: utf-8 -*-
{
    "name": "SGT Advanced Sales Quotation (PDF QWeb)",
    "version": "19.0.1.0.0",
    "category": "Sales/Sales",
    "summary": "Mẫu Báo giá PDF QWeb chuyên nghiệp cho SaigonTrade với Logo, QR Code động, format VNĐ, số tiền bằng chữ và 3 giao diện theo phân khúc khách hàng",
    "description": """
        Mô-đun Thiết kế Mẫu Báo Giá Nâng Cao Cho SaigonTrade (SGT):
        ===========================================================
        - Thiết kế báo giá QWeb PDF chuẩn nhận diện thương hiệu SaigonTrade (SGT).
        - Hỗ trợ tiếng Việt hoàn chỉnh, font Roboto/DejaVu Sans sắc nét, không lỗi dấu.
        - Định dạng số tiền chuẩn VNĐ (#,##0 ₫) và tự động chuyển số tiền thành chữ tiếng Việt chuẩn kế toán.
        - Tích hợp mã QR Code động: Hỗ trợ Cổng Portal báo giá trực tuyến, VietQR thanh toán nhanh qua App ngân hàng, hoặc Mã xác thực chứng từ số.
        - Đa dạng phong cách mẫu báo giá theo phân khúc khách hàng (Customer Segment / Brand Styles):
            + SaigonTrade Corporate Blue: Chuẩn doanh nghiệp B2B & Nhà nước.
            + SaigonTrade Modern Teal: Dành cho doanh nghiệp công nghệ, Startup & SME.
            + SaigonTrade VIP Luxury Gold: Dành cho khách hàng VIP, Tập đoàn lớn & Hợp đồng giá trị cao.
        - Bảng sản phẩm hiển thị ảnh đại diện, mã SKU, mô tả kỹ thuật chi tiết, đơn giá, chiết khấu và thuế VAT.
        - Điều khoản thương mại (Terms & Conditions) chuẩn mực: Thời hạn hiệu lực, giao hàng, bảo hành, thông tin tài khoản ngân hàng thụ hưởng Vietcombank.
        - Hộp chữ ký đại diện hai bên và con dấu số SaigonTrade.
    """,
    "author": "Nguyễn Văn Công / SGT",
    "website": "https://saigontrade.vn",
    "license": "LGPL-3",
    "depends": [
        "base",
        "sale",
        "product",
    ],
    "data": [
        "data/report_paperformat_data.xml",
        "data/res_company_data.xml",
        "report/sale_quotation_report.xml",
        "report/report_quotation_advanced_template.xml",
        "report/report_style_corporate.xml",
        "report/report_style_modern.xml",
        "report/report_style_luxury.xml",
        "views/res_partner_views.xml",
        "views/res_company_views.xml",
        "views/res_config_settings_views.xml",
        "views/sale_order_views.xml",
        "data/sample_demo_data.xml",
    ],
    "assets": {},
    "application": False,
    "installable": True,
    "auto_install": False,
}
