# ODOO-SGT-ADDON-PROJECT

Tổng hợp **22 custom addons cho Odoo 19** được phát triển trong quá trình **Thực tập Tốt nghiệp (Vị trí TTS Python / Odoo Developer)**. Bộ module tập trung giải quyết các bài toán thực tế về quản trị CRM Pipeline, phân tích dữ liệu bán hàng, tự động hóa quy trình Sales, báo cáo PDF/Excel, AI Agent và đồng bộ dữ liệu đa hệ thống cho doanh nghiệp (SaigonTrade / GEAREA).

---

## Công nghệ sử dụng

- **Nền tảng & Backend:** Odoo 19, Python 3, PostgreSQL 16, Docker
- **Frontend & UI:** OWL (Odoo Web Library), QWeb, XML Views, SCSS
- **Báo cáo & In ấn:** QWeb PDF (`wkhtmltopdf`), `xlsxwriter`, `openpyxl`, Pivot & Graph Views
- **Tích hợp & Tự động hóa:** REST API (`http.Controller`), XML-RPC, HubSpot API, Google Sheets API, Scheduled Actions (`ir.cron`), SMTP Email
- **AI Workflow:** LangGraph / LLM Tool Calling (`ai_crm_agent`), phân loại dữ liệu tự động (`sgt_crm_lost_analysis`)

---

## Danh sách 22 Addons

### 1. CRM Pipeline, Phân tích & Báo cáo (Analytics & Reporting)

| Module | Tên hiển thị | Phụ thuộc chính | Mô tả chức năng |
| :--- | :--- | :--- | :--- |
| `sgt_crm_pipeline_export` | SGT CRM Pipeline Excel Export | `crm`, `sales_team`, `utm`, `web` | Cho phép Sales Manager xuất CRM Pipeline ra file XLSX theo bộ lọc hiện tại trên Kanban/List hoặc qua Wizard (thời gian, team, stage, owner, source, event), gồm sheet `Summary` với công thức KPI, 3 biểu đồ Excel native và sheet `Pipeline Detail` có dòng tổng doanh số cuối file. |
| `sgt_crm_pipeline_aging` | SGT Sales Pipeline Aging Report | `crm`, `mail`, `base_setup` | Cấu hình ngưỡng ngày tối đa cho từng `crm.stage`, theo dõi thời gian Deal nằm tại stage (`age_days`), cảnh báo trực quan trên Kanban/List/Pivot/Graph và cron job tự động tạo Activity + gửi Email SMTP cho Sales Manager khi Deal quá hạn. |
| `sgt_crm_analytics` | SGT CRM Analytics | `crm`, `web` | Dashboard phân tích CRM Sales xây dựng bằng OWL, hỗ trợ lọc động theo thời gian, nhân viên, nguồn, sự kiện, quốc gia và xuất báo cáo PDF. |
| `sgt_crm_lost_analysis` | SGT CRM Lost Deal Analysis | `crm`, `web`, `sales_team`, `utm` | Phân tích nguyên nhân Deal thua (`Lost`), phân loại tự động bằng AI/từ khóa, theo dõi đối thủ cạnh tranh (`competitor_id`), sự kiện và dashboard phân tích Lost Deals. |
| `sgt_lead_source_tracking` | SGT Lead Source & Campaign Tracking | `base`, `crm`, `utm`, `sale_crm` | Theo dõi nguồn khách hàng đa kênh (Facebook, TikTok, Website, Event, HubSpot, Referral), quản lý chi phí chiến dịch và tự động tính tỷ lệ chuyển đổi, CPL, CAC, ROI. |
| `sgt_sales_kpi` | SGT Sales KPI Management | `base`, `mail`, `sale`, `crm` | Quản lý mục tiêu doanh số KPI Sales theo tháng/đội ngũ, đối chiếu doanh số thực tế, dự báo hoàn thành và bảng xếp hạng nhân viên. |
| `gearea_weekly_report` | GEAREA Weekly Report | `crm` | Wizard tạo báo cáo vận hành tuần dạng PDF (QWeb) tổng hợp số liệu CRM và matchmaking của GEAREA theo khoảng thời gian chọn. |
| `sgt_hr_analytics` | SGT HR Analytics | `hr_attendance`, `web` | Dashboard phân tích dữ liệu chấm công nhân sự (HR Attendance) sử dụng OWL. |

### 2. Tự động hóa Sales, Hoa hồng & Matchmaking

| Module | Tên hiển thị | Phụ thuộc chính | Mô tả chức năng |
| :--- | :--- | :--- | :--- |
| `sgt_commission` | SGT Sales Commission Management | `base`, `mail`, `crm`, `sale`, `account` | Tính hoa hồng Sales tự động theo chính sách bậc thang/tỷ lệ dựa trên Deal Won hoặc Hóa đơn đã thanh toán, hỗ trợ quyết toán hoa hồng (`commission.settlement`). |
| `sgt_sale_quotation_advanced` | SGT Advanced Sales Quotation (PDF QWeb) | `base`, `sale`, `product` | Mẫu báo giá PDF QWeb chuyên nghiệp cho SaigonTrade tích hợp logo, QR Code động, định dạng tiền tệ VNĐ, đọc số tiền bằng chữ và 3 phong cách giao diện (Corporate Blue, Modern Teal, VIP Luxury Gold). |
| `sgt_bulk_deal` | SGT Bulk Deal | `base`, `contacts`, `crm`, `utm`, `sgt_contact_sync` | Wizard tạo hàng loạt CRM Deals từ danh sách Contacts được chọn, hỗ trợ gán nguồn và thông tin sự kiện. |
| `sgt_matchmaking` | SGT Match Making | `contacts` | Quản lý nghiệp vụ kết nối giao thương (Business Matchmaking) giữa các đối tác/khách hàng trong danh bạ Contacts. |
| `sgt_matchmaking_scoring` | SGT Matchmaking Scoring | `contacts`, `sgt_matchmaking` | Chấm điểm độ phù hợp và gợi ý kết nối các doanh nghiệp dựa trên thuộc tính của Contact. |

### 3. AI Agent & Tích hợp đa hệ thống (Integrations & Sync)

| Module | Tên hiển thị | Phụ thuộc chính | Mô tả chức năng |
| :--- | :--- | :--- | :--- |
| `ai_crm_agent` | AI CRM Lead Generator | `base`, `base_setup`, `web`, `crm`, `mail` | AI Agent (LangGraph) tự động crawl và trích xuất thông tin doanh nghiệp từ website theo template cấu hình động, kiểm tra trùng lặp, chuẩn hóa dữ liệu và tạo CRM Lead. |
| `sgt_contact_sync` | SGT Contact Sync | `base`, `crm` | Đồng bộ danh bạ Contacts từ hệ thống Odoo 1 sang Odoo 2 qua XML-RPC. |
| `sgt_deal_sync` | SGT Deal Sync | `base`, `crm`, `utm`, `sgt_contact_sync` | Đồng bộ CRM Deals từ Odoo 1 sang Odoo 2 qua XML-RPC kèm cơ chế ghi nhận trạng thái và retry. |
| `sgt_bidirectional_contact_sync` | SGT Bidirectional Contact Sync | `base`, `contacts` | Đồng bộ hai chiều thông tin Contact giữa Odoo và HubSpot. |
| `sgt_hubspot_deal_sync` | SGT HubSpot Deal Sync | `crm` | Đồng bộ CRM Deals từ Odoo sang HubSpot thông qua HubSpot API và Scheduled Action. |
| `sgt_google_sheet_log` | SGT Google Sheet Deal Log | `base`, `crm`, `sgt_bulk_deal` | Tự động ghi log thông tin các CRM Deals vừa tạo từ Bulk Deal Wizard lên Google Sheets. |
| `sgt_social_crm` | SGT Social CRM | `base`, `crm` | REST API Controller tiếp nhận dữ liệu từ Facebook/TikTok để tự động tạo CRM Deals kèm thông tin bài viết và profile khách hàng. |
| `sgt_attachment_api` | SGT Attachment API | `base`, `crm` | API cho phép ứng dụng bên ngoài tải ảnh chụp màn hình/tệp đính kèm trực tiếp lên bản ghi CRM Deal. |

### 4. Cộng tác & Quản lý tài liệu (Productivity)

| Module | Tên hiển thị | Phụ thuộc chính | Mô tả chức năng |
| :--- | :--- | :--- | :--- |
| `gearea_discuss_folder` | GEAREA Discuss Folder | `base`, `mail` | Quản lý cây thư mục phân cấp, lưu trữ tài liệu, hình ảnh, bài viết, catalogue và liên kết Drive trực tiếp trong các kênh thảo luận Odoo Discuss. |

---

## Hướng dẫn sử dụng nhanh (Odoo 19)

1. Clone repository vào thư mục `addons` của Odoo (hoặc mount vào `/mnt/extra-addons` trong Docker):
   ```bash
   git clone https://github.com/nguyencong-dev/ODOO-SGT-ADDON-PROJECT.git addons
   ```
2. Khai báo đường dẫn trong `odoo.conf`:
   ```ini
   [options]
   addons_path = /mnt/extra-addons
   ```
3. Cài đặt các thư viện Python bổ sung tùy theo module sử dụng (ví dụ `xlsxwriter` cho `sgt_crm_pipeline_export`, hoặc `ai_crm_agent/requirements.txt` cho `ai_crm_agent`).
4. Cập nhật danh sách ứng dụng (**Apps > Update Apps List**) hoặc cài đặt qua CLI:
   ```bash
   odoo -c /etc/odoo/odoo.conf -d <ten_database> -i <ten_module> --stop-after-init
   ```

---

## Tác giả

- **Nguyễn Văn Công** — Thực tập sinh Python / Odoo
- GitHub: [@nguyencong-dev](https://github.com/nguyencong-dev)
