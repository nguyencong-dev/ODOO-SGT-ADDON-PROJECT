# -*- coding: utf-8 -*-
{
    "name": "GEAREA Discuss Folder",
    "version": "19.0.1.5.0",
    "category": "Discuss/Productivity",
    "summary": "Quản lý cây thư mục phân cấp, lưu trữ tài liệu, hình ảnh, bài viết, catalogue trong kênh thảo luận",
    "description": """
        Hệ thống Thư mục phân cấp trong Kênh Discuss:
        ---------------------------------------------
        - Tạo cây thư mục phân cấp cha - con trong từng kênh thảo luận.
        - Phân quyền: Admin / Trưởng kênh thiết lập cây thư mục; Thành viên duyệt và lưu file/ảnh/catalogue/ghi chú vào thư mục có sẵn.
        - Lưu trữ đa dạng: File tài liệu, Catalogue PDF/Excel, Hình ảnh, Bài viết / Nội dung HTML phong phú.
        - Giới hạn file tải lên 25 MB và hỗ trợ liên kết Google Drive cho file lớn hơn.
        - Xem trước tài liệu, hình ảnh trực quan với giao diện Explorer Searchpanel.
        - Tích hợp Smart Button 'Kho tài liệu' trực tiếp tại Kênh thảo luận.
    """,
    "author": "GEAREA",
    "license": "LGPL-3",
    "depends": [
        "base",
        "mail",
    ],
    "data": [
        "security/discuss_folder_security.xml",
        "security/ir.model.access.csv",
        "views/discuss_channel_folder_views.xml",
        "views/discuss_folder_item_views.xml",
        "views/discuss_channel_views.xml",
        "views/discuss_folder_menus.xml",
    ],
    "assets": {
        "web.assets_backend": [
            "gearea_discuss_folder/static/src/folder_explorer.js",
            "gearea_discuss_folder/static/src/folder_explorer.xml",
            "gearea_discuss_folder/static/src/folder_explorer.scss",
            "gearea_discuss_folder/static/src/discuss_channel_folder_action.js",
            "gearea_discuss_folder/static/src/discuss_channel_folder_content.xml",
        ],
    },
    "application": False,
    "installable": True,
    "auto_install": False,
}

