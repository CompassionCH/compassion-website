##############################################################################
#
#    Copyright (C) 2026 Compassion CH (http://www.compassion.ch)
#
#    The licence is in the file __manifest__.py
#
##############################################################################
from odoo import models


class ThemeUtils(models.AbstractModel):
    _inherit = "theme.utils"

    def _theme_compassion_2025_post_copy(self, mod):
        result = super()._theme_compassion_2025_post_copy(mod)
        website = self.env["website"].browse(self.env.context.get("website_id"))
        if website.is_my_compassion:
            website._copy_my2_website_views()
        return result
