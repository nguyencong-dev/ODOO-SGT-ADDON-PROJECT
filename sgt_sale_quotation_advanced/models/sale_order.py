# -*- coding: utf-8 -*-
import io
import base64
from datetime import timedelta
from odoo import models, fields, api, _

try:
    import qrcode
except ImportError:
    qrcode = None

try:
    import num2words
except ImportError:
    num2words = None


class SaleOrder(models.Model):
    _inherit = 'sale.order'

    # Template Style & Segmentation
    quotation_template_style = fields.Selection([
        ('saigontrade_corporate', 'SaigonTrade Tiêu Chuẩn (Corporate Blue)'),
        ('saigontrade_modern', 'SaigonTrade Hiện Đại (Modern Teal)'),
        ('saigontrade_luxury', 'SaigonTrade VIP Luxury (Gold & Charcoal)'),
    ], string="Phong cách Báo giá", default='saigontrade_corporate', required=True,
       help="Lựa chọn giao diện mẫu báo giá PDF phù hợp với thương hiệu và đối tượng khách hàng")

    # QR Code Options
    qr_code_type = fields.Selection([
        ('portal', 'Cổng báo giá trực tuyến (Online Portal URL)'),
        ('vietqr', 'Thanh toán nhanh VietQR (Quick Payment)'),
        ('verify', 'Xác thực báo giá điện tử (Quotation Verification)'),
    ], string="Loại Mã QR", default='portal', required=True,
       help="Quy định nội dung mã QR động in trên báo giá")

    qr_code_target_data = fields.Char(
        string="Nội dung mã QR",
        compute="_compute_qr_code_image",
        store=False
    )
    qr_code_image = fields.Binary(
        string="Hình ảnh Mã QR",
        compute="_compute_qr_code_image",
        store=False
    )

    # Vietnamese Amount in Words
    amount_to_words = fields.Char(
        string="Số tiền bằng chữ (VNĐ)",
        compute="_compute_amount_to_words",
        store=True,
        help="Số tiền tổng cộng được chuyển thành chữ tiếng Việt chuẩn kế toán"
    )

    # Quotation Display Options
    show_product_image = fields.Boolean(
        string="Hiển thị ảnh sản phẩm",
        default=True,
        help="Bật/tắt cột hình ảnh minh họa sản phẩm trên bảng báo giá"
    )
    show_product_code = fields.Boolean(
        string="Hiển thị mã SKU",
        default=True,
        help="Bật/tắt mã nội bộ (Internal Reference) của sản phẩm"
    )
    show_discount_column = fields.Boolean(
        string="Hiển thị cột chiết khấu",
        default=True,
        help="Hiển thị cột % chiết khấu nếu có sản phẩm được giảm giá"
    )
    show_tax_column = fields.Boolean(
        string="Hiển thị cột thuế GTGT",
        default=True,
        help="Hiển thị tỷ lệ thuế VAT của từng dòng sản phẩm"
    )

    # Titles & Headers
    quotation_title = fields.Char(
        string="Tiêu đề Báo giá",
        default="BẢNG BÁO GIÁ DỊCH VỤ & THIẾT BỊ"
    )
    quotation_subtitle = fields.Char(
        string="Phụ đề Báo giá",
        default="SALES QUOTATION"
    )

    # Commercial Terms & Delivery
    delivery_lead_time = fields.Char(
        string="Thời gian giao hàng",
        default="03 - 07 ngày làm việc kể từ ngày nhận tạm ứng"
    )
    delivery_location = fields.Char(
        string="Địa điểm giao hàng",
        default="Bàn giao & lắp đặt tận nơi theo yêu cầu của Khách hàng"
    )
    warranty_policy = fields.Char(
        string="Chính sách bảo hành",
        default="12 - 24 tháng chính hãng. Hỗ trợ kỹ thuật 24/7 từ SaigonTrade"
    )
    payment_schedule = fields.Char(
        string="Phương thức thanh toán",
        default="Tạm ứng 50% khi ký báo giá/hợp đồng, 50% còn lại trong vòng 05 ngày sau nghiệm thu bàn giao"
    )
    custom_terms = fields.Html(
        string="Điều khoản thương mại bổ sung",
        help="Ghi chú điều khoản bổ sung đặc thù cho đơn hàng này"
    )

    # Banking Info
    bank_name = fields.Char(
        string="Ngân hàng thụ hưởng",
        compute="_compute_bank_info",
        store=True,
        readonly=False
    )
    bank_account_number = fields.Char(
        string="Số tài khoản thụ hưởng",
        compute="_compute_bank_info",
        store=True,
        readonly=False
    )
    bank_account_holder = fields.Char(
        string="Chủ tài khoản thụ hưởng",
        compute="_compute_bank_info",
        store=True,
        readonly=False
    )

    # Salesperson Info
    salesperson_phone = fields.Char(
        string="SĐT Nhân viên KD",
        compute="_compute_salesperson_info",
        store=True
    )
    salesperson_email = fields.Char(
        string="Email Nhân viên KD",
        compute="_compute_salesperson_info",
        store=True
    )

    # Customer Segment Display (Related)
    partner_segment = fields.Selection(
        related='partner_id.customer_segment',
        string="Phân khúc KH",
        readonly=True
    )

    # Representative for Signing
    company_representative_name = fields.Char(
        string="Đại diện SaigonTrade ký",
        compute="_compute_representative_info",
        store=True,
        readonly=False
    )
    company_representative_title = fields.Char(
        string="Chức vụ đại diện SGT",
        compute="_compute_representative_info",
        store=True,
        readonly=False
    )

    # -------------------------------------------------------------------------
    # ONCHANGE & COMPUTE METHODS
    # -------------------------------------------------------------------------
    @api.onchange('partner_id')
    def _onchange_partner_id_segment(self):
        """Automatically select quotation template style based on customer segment."""
        if self.partner_id:
            segment = self.partner_id.customer_segment
            if segment == 'vip':
                self.quotation_template_style = 'saigontrade_luxury'
            elif segment == 'sme':
                self.quotation_template_style = 'saigontrade_modern'
            else:
                self.quotation_template_style = 'saigontrade_corporate'

            # Default validity date to 30 days ahead if empty
            if not self.validity_date:
                self.validity_date = fields.Date.context_today(self) + timedelta(days=30)

    @api.depends('company_id')
    def _compute_bank_info(self):
        for order in self:
            company = order.company_id or self.env.company
            order.bank_name = company.sgt_bank_name or "Vietcombank - CN TP.HCM"
            order.bank_account_number = company.sgt_bank_account_number or "0071009988999"
            order.bank_account_holder = company.sgt_bank_account_holder or company.name

    @api.depends('company_id')
    def _compute_representative_info(self):
        for order in self:
            company = order.company_id or self.env.company
            order.company_representative_name = company.sgt_representative_name or "Nguyễn Tấn Nghĩa"
            order.company_representative_title = company.sgt_representative_title or "Tổng Giám Đốc"

    @api.depends('user_id', 'user_id.phone', 'user_id.mobile', 'user_id.email')
    def _compute_salesperson_info(self):
        for order in self:
            if order.user_id:
                order.salesperson_phone = order.user_id.phone or order.user_id.mobile or ""
                order.salesperson_email = order.user_id.email or ""
            else:
                order.salesperson_phone = ""
                order.salesperson_email = ""

    @api.depends('amount_total', 'currency_id')
    def _compute_amount_to_words(self):
        for order in self:
            order.amount_to_words = order._vietnamese_amount_to_words(
                order.amount_total,
                order.currency_id.name if order.currency_id else 'VND'
            )

    @api.depends('name', 'amount_total', 'qr_code_type', 'partner_id', 'company_id')
    def _compute_qr_code_image(self):
        for order in self:
            data = order._get_qr_code_payload()
            order.qr_code_target_data = data
            order.qr_code_image = order._generate_qr_code_image(data)

    # -------------------------------------------------------------------------
    # HELPER UTILITIES
    # -------------------------------------------------------------------------
    def _get_qr_code_payload(self):
        """Construct QR string according to qr_code_type."""
        self.ensure_one()
        base_url = self.get_base_url()
        if self.qr_code_type == 'portal':
            portal_path = self.get_portal_url() if hasattr(self, 'get_portal_url') else f"/my/orders/{self.id}"
            return f"{base_url}{portal_path}"
        elif self.qr_code_type == 'vietqr':
            # VietQR deep link / banking payload syntax
            stk = self.bank_account_number or "0071009988999"
            amt = int(round(self.amount_total or 0))
            memo = f"THANH TOAN {self.name}".replace(" ", "%20")
            return f"https://img.vietqr.io/image/VCB-{stk}-compact2.png?amount={amt}&addInfo={memo}"
        else: # verify
            date_str = self.date_order.strftime('%d/%m/%Y') if self.date_order else ""
            partner_name = self.partner_id.name or ""
            amt = int(round(self.amount_total or 0))
            return f"SAIGONTRADE|VERIFY:{self.name}|DATE:{date_str}|CUST:{partner_name}|AMT:{amt}VND|TAXID:0316889988"

    def _generate_qr_code_image(self, data):
        """Generate high-contrast QR code as base64 PNG."""
        if not qrcode or not data:
            return False
        try:
            qr = qrcode.QRCode(
                version=1,
                error_correction=qrcode.constants.ERROR_CORRECT_M,
                box_size=5,
                border=1,
            )
            qr.add_data(data)
            qr.make(fit=True)
            img = qr.make_image(fill_color="black", back_color="white")
            buffer = io.BytesIO()
            img.save(buffer, format="PNG")
            return base64.b64encode(buffer.getvalue())
        except Exception:
            return False

    def _vietnamese_amount_to_words(self, amount, currency_code='VND'):
        """Convert float amount to grammatically correct Vietnamese words."""
        if not amount:
            return "Không đồng chẵn."

        amt_int = int(round(amount))
        unit = "đồng" if currency_code == 'VND' else "đô la Mỹ" if currency_code == 'USD' else currency_code

        if num2words:
            try:
                words = num2words.num2words(amt_int, lang='vi').strip()
                words = words.capitalize()
                return f"{words} {unit} chẵn."
            except Exception:
                pass

        # Fallback pure-python Vietnamese converter if num2words is unavailable
        return f"{self._fallback_num_to_vi_words(amt_int)} {unit} chẵn."

    def _fallback_num_to_vi_words(self, n):
        """Simple reliable fallback for Vietnamese integer conversion."""
        if n == 0:
            return "Không"
        digits = ["không", "một", "hai", "ba", "bốn", "năm", "sáu", "bảy", "tám", "chín"]
        units = ["", "nghìn", "triệu", "tỷ", "nghìn tỷ", "triệu tỷ"]

        def read_three(num, full=False):
            hundred = num // 100
            remainder = num % 100
            ten = remainder // 10
            unit = remainder % 10
            res = []
            if hundred > 0 or full:
                res.append(digits[hundred] + " trăm")
            if ten > 1:
                res.append(digits[ten] + " mươi")
                if unit == 1:
                    res.append("mốt")
                elif unit == 5:
                    res.append("lăm")
                elif unit > 0:
                    res.append(digits[unit])
            elif ten == 1:
                res.append("mười")
                if unit == 5:
                    res.append("lăm")
                elif unit > 0:
                    res.append(digits[unit])
            elif ten == 0 and unit > 0:
                if hundred > 0 or full:
                    res.append("lẻ")
                res.append(digits[unit])
            return " ".join(res)

        parts = []
        unit_idx = 0
        while n > 0:
            part = n % 1000
            if part > 0:
                full = (n >= 1000)
                part_text = read_three(part, full)
                unit_name = units[unit_idx]
                parts.insert(0, f"{part_text} {unit_name}".strip())
            n //= 1000
            unit_idx += 1
        res_str = " ".join(parts).strip().capitalize()
        return res_str

    # -------------------------------------------------------------------------
    # PRINT ACTION
    # -------------------------------------------------------------------------
    def action_print_quotation_advanced(self):
        """Print Advanced Quotation PDF."""
        self.ensure_one()
        return self.env.ref(
            'sgt_sale_quotation_advanced.action_report_sale_quotation_advanced'
        ).report_action(self)


class SaleOrderLine(models.Model):
    _inherit = 'sale.order.line'

    tax_display_text = fields.Char(
        string="Hiển thị Thuế",
        compute="_compute_tax_display_text"
    )

    @api.depends('tax_ids', 'tax_ids.description', 'tax_ids.name', 'tax_ids.amount')
    def _compute_tax_display_text(self):
        import re
        for line in self:
            if not line.tax_ids:
                line.tax_display_text = "0%"
                continue
            parts = []
            for t in line.tax_ids:
                desc = t.description or ""
                clean_desc = re.sub(r'<[^>]+>', '', str(desc)).strip()
                if clean_desc:
                    parts.append(clean_desc)
                elif t.amount is not False and t.amount is not None:
                    parts.append(f"{t.amount:g}%")
                else:
                    parts.append(t.name or "")
            line.tax_display_text = ", ".join(parts) if parts else "0%"

