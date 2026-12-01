{
    "name": "SGT HR Analytics",
    "version": "19.0.1.0.0",
    "category": "Human Resources",
    "summary": "HR Attendance Analytics Dashboard",
    "author": "SGT",
    "depends": [
        "hr_attendance",
        "web",
    ],
    "data": [
        "views/dashboard_views.xml",
    ],
    "assets": {
        "web.assets_backend": [
            "sgt_hr_analytics/static/src/js/hr_dashboard.js",
            "sgt_hr_analytics/static/src/xml/hr_dashboard.xml",
            "sgt_hr_analytics/static/src/scss/hr_dashboard.scss",
        ],
    },
    "application": True,
    "installable": True,
    "license": "LGPL-3",
}