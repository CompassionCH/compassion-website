##############################################################################
#
#    Copyright (C) 2025 Compassion CH (http://www.compassion.ch)
#    @author: Nathan Felber <nfelber@compassion.ch>
#
#    The licence is in the file __manifest__.py
#
##############################################################################
from odoo import _, http
from odoo.http import request

from .my2_child_pictures import _visible_sponsorships


class MyCompassionUserController(http.Controller):
    @http.route("/my2/dashboard", type="http", auth="user", website=True, sitemap=False)
    def my2_render_dashboard_page(self, **kwargs):
        """
        Renders the dashboard page according to the logged-in user's role
        (sponsor, donor or volunteer).
        return: An HTTP response containing a rendered template with the dashboard.
        """

        partner = request.env.user.partner_id
        has_unread_correspondence = partner.has_unread_correspondence()
        vignettes_data = self._get_vignettes(partner)
        new_pictures = self._get_new_pictures_hint(partner)

        return request.render(
            "my_compassion.my2_dashboard_page",
            {
                "has_unread_correspondence": has_unread_correspondence,
                "sorted_vignettes": vignettes_data,
                "partner": partner,
                "new_pictures": new_pictures,
            },
        )

    def _get_new_pictures_hint(self, partner):
        """The dashboard hint for pictures that arrived in the last 90 days
        and that the sponsor has not seen on the child's Pictures page.

        :return: dict with label and href, or None
        """
        if not partner.is_sponsor:
            return None
        children = (
            request.env["my2.child.picture.visit"]
            .sudo()
            ._get_children_with_new_pictures(partner, _visible_sponsorships(partner))
        )
        if not children:
            return None
        if len(children) == 1:
            label = _(
                "A new picture of %(name)s has arrived!",
                name=children.sudo().preferred_name,
            )
        else:
            label = _("New pictures of your children have arrived!")
        return {
            "label": label,
            "href": f"/my2/children/pictures?child_id={children[0].id}",
        }

    def _get_vignettes(self, partner):
        vignettes = [
            {
                "key": "sponsorship",
                "template": "my_compassion.dashboard_sponsorship_vignette",
                # Low priority number -> Shows first in page
                "priority": 0 - partner.is_sponsor * 100,
                "number_sponsorships": partner.number_sponsorships,
            },
            {
                "key": "donations",
                "template": "my_compassion.dashboard_donations_vignette",
                "priority": 1 - partner.is_donor * 100,
            },
        ]
        return sorted(vignettes, key=lambda v: v["priority"])
