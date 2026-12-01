# -*- coding: utf-8 -*-
from odoo import models, fields


class ResCompany(models.Model):
    _inherit = 'res.company'

    sgt_short_name = fields.Char(
        string="Tên viết tắt SaigonTrade",
        default="SaigonTrade Corp",
        help="Tên thương hiệu xuất hiện trên tiêu đề và watermark báo giá"
    )
    sgt_tax_id = fields.Char(
        string="Mã số thuế SGT",
        default="0316889988",
        help="Mã số thuế chính thức của SaigonTrade"
    )
    sgt_hotline = fields.Char(
        string="Hotline CSKH / Báo giá",
        default="028.3910.8888",
        help="Số điện thoại hotline in trên header báo giá"
    )
    sgt_email = fields.Char(
        string="Email nhận báo giá",
        default="sales@saigontrade.vn",
        help="Email liên hệ kinh doanh của SaigonTrade"
    )
    sgt_website = fields.Char(
        string="Website chính thức",
        default="https://saigontrade.vn"
    )
    sgt_address = fields.Char(
        string="Địa chỉ trụ sở chính",
        default="Tòa nhà Saigon Trade Center, 37 Tôn Đức Thắng, P. Bến Nghé, Quận 1, TP. Hồ Chí Minh"
    )

    # Banking Info for Quotation Payment
    sgt_bank_name = fields.Char(
        string="Ngân hàng thụ hưởng",
        default="Ngân hàng TMCP Ngoại thương Việt Nam (Vietcombank) - CN TP.HCM"
    )
    sgt_bank_account_number = fields.Char(
        string="Số tài khoản thụ hưởng",
        default="0071009988999"
    )
    sgt_bank_account_holder = fields.Char(
        string="Chủ tài khoản thụ hưởng",
        default="CÔNG TY TNHH THƯƠNG MẠI DỊCH VỤ SAIGONTRADE"
    )
    sgt_bank_swift_code = fields.Char(
        string="Mã SWIFT",
        default="BFTVVNVX007"
    )

    # Branding assets
    sgt_quotation_logo = fields.Binary(
        string="Logo Báo giá SGT (Tùy chỉnh)",
        attachment=True,
        help="Logo riêng cho mẫu in PDF (nếu để trống sẽ dùng logo chuẩn công ty)"
    )
    sgt_stamp_signature_image = fields.Binary(
        string="Con dấu & Chữ ký Giám đốc",
        attachment=True,
        help="Hình ảnh con dấu tròn và chữ ký đại diện doanh nghiệp"
    )
    sgt_representative_name = fields.Char(
        string="Người đại diện ký duyệt",
        default="Nguyễn Tấn Nghĩa"
    )
    sgt_representative_title = fields.Char(
        string="Chức vụ người đại diện",
        default="Tổng Giám Đốc"
    )

    # Default Template & Terms
    sgt_default_template_style = fields.Selection([
        ('saigontrade_corporate', 'Doanh nghiệp Tiêu chuẩn (Corporate Blue)'),
        ('saigontrade_modern', 'Hiện đại & Tinh gọn (Modern Teal)'),
        ('saigontrade_luxury', 'Khách hàng VIP Luxury (Gold & Charcoal)'),
    ], string="Mẫu Báo giá Mặc định", default='saigontrade_corporate')

    sgt_default_terms_conditions = fields.Html(
        string="Điều khoản thương mại mặc định",
        default="""
        <ol>
            <li><strong>Hiệu lực báo giá:</strong> Báo giá có hiệu lực trong vòng 30 ngày kể từ ngày ban hành.</li>
            <li><strong>Thời gian giao hàng:</strong> Trong vòng 03 - 07 ngày làm việc kể từ ngày nhận đủ tiền tạm ứng.</li>
            <li><strong>Địa điểm giao hàng:</strong> Giao hàng và hỗ trợ cài đặt tận nơi tại địa chỉ công trình/kho của bên Mua.</li>
            <li><strong>Phương thức thanh toán:</strong> Chuyển khoản ngân hàng theo thông tin tài khoản SaigonTrade được cung cấp.</li>
            <li><strong>Chính sách bảo hành:</strong> Bảo hành chính hãng 12 - 24 tháng theo tiêu chuẩn nhà sản xuất. Hỗ trợ kỹ thuật 24/7.</li>
        </ol>
        """
    )
