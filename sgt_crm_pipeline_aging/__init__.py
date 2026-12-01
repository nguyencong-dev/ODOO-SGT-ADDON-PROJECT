# -*- coding: utf-8 -*-
from . import models

def post_init_hook(env):
    """Khởi tạo giá trị ban đầu cho các lead đã tồn tại."""
    cr = env.cr
    cr.execute("""
        UPDATE crm_lead
        SET entered_stage_date = COALESCE(date_last_stage_update, create_date, NOW())
        WHERE date_last_stage_update IS NOT NULL OR entered_stage_date IS NULL;
    """)
    leads = env['crm.lead'].search([
        ('type', '=', 'opportunity'),
        ('active', '=', True),
    ])
    if leads:
        leads._compute_age_days()
