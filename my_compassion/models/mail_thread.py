##############################################################################
#
#    Copyright (C) 2026 Compassion CH (http://www.compassion.ch)
#
#    The licence is in the file __manifest__.py
#
##############################################################################
from odoo import models


class MailThread(models.AbstractModel):
    _inherit = "mail.thread"

    def _notify_get_action_link(self, link_type, **kwargs):
        # A record's base url can be a MyCompassion domain (its website or its
        # company's website), but notification buttons are for staff: point them
        # to the backend (web.base.url).
        link = super()._notify_get_action_link(link_type, **kwargs)
        if not self or not link:
            return link
        backend_url = self.env["ir.config_parameter"].sudo().get_param("web.base.url")
        base_url = self[0].get_base_url()
        if base_url and link.startswith(base_url):
            link = backend_url.rstrip("/") + link[len(base_url) :]
        return link
