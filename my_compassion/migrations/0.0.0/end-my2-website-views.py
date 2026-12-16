##############################################################################
#
#    Copyright (C) 2026 Compassion CH (http://www.compassion.ch)
#
#    The licence is in the file __manifest__.py
#
##############################################################################
from odoo import SUPERUSER_ID, api


def migrate(cr, version):
    """Copy the portal's bound views once their translations are loaded.

    Runs at every version change: a website that has its copies is left as is.
    """
    env = api.Environment(cr, SUPERUSER_ID, {})
    env["website"].search([("is_my_compassion", "=", True)])._copy_my2_website_views()
