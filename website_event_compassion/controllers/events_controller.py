##############################################################################
#
#    Copyright (C) 2018 Compassion CH (http://www.compassion.ch)
#    Releasing children from poverty in Jesus' name
#    @author: Emanuel Cino
#
#    The licence is in the file __manifest__.py
#
##############################################################################
from datetime import datetime

from werkzeug.exceptions import NotFound

from odoo import _, fields, http
from odoo.http import Controller, request

from odoo.addons.website.models.ir_http import sitemap_qs2dom
from odoo.addons.website_sale.controllers.main import WebsiteSale

EVENTS_URL = "/events"
# Largest public participant picture, in pixels (T3630).
PUBLIC_PHOTO_MAX_SIZE = 1920


class EventsController(Controller):
    def sitemap_events(env, rule, qs):
        today = fields.Date.to_string(datetime.today())
        events = env["crm.event.compassion"]
        dom = sitemap_qs2dom(qs, EVENTS_URL, events._rec_name)
        dom += request.website.website_domain()
        dom += [("website_published", "=", True), ("end_date", ">=", today)]
        slug = env["ir.http"]._slug
        for reg in events.search(dom):
            loc = f"/event/{slug(reg)}"
            if not qs or qs.lower() in loc:
                yield {"loc": loc}

    def sitemap_participants(env, rule, qs):
        registrations = env["event.registration"].sudo()
        today = fields.Date.to_string(datetime.today())
        dom = sitemap_qs2dom(qs, "/event", registrations._rec_name)
        dom += request.website.website_domain()
        dom += [("website_published", "=", True), ("event_id.date_end", ">=", today)]
        slug = env["ir.http"]._slug
        for reg in registrations.search(dom):
            loc = f"/event/{slug(reg.compassion_event_id)}/{slug(reg)}"
            if not qs or qs.lower() in loc:
                yield {"loc": loc}

    @http.route("/events", auth="public", website=True, sitemap=True)
    def list(self, **kwargs):
        today = fields.Date.to_string(datetime.today())
        # Events that are set to finish after today
        events_domain = [
            ("website_published", "=", True),
            ("end_date", ">=", today),
        ] + request.website.website_domain()
        started_events = request.env["crm.event.compassion"].search(
            events_domain, order="start_date asc", limit=10
        )
        if len(started_events) == 1:
            return request.redirect("/event/" + str(started_events.id))
        return request.render(
            "website_event_compassion.list", {"events": started_events}
        )

    ###################################################
    # Methods for the event page and event registration
    ###################################################
    @http.route(
        '/event/<model("crm.event.compassion"):event>',
        auth="public",
        website=True,
        sitemap=sitemap_events,
    )
    def event_page(self, event, **kwargs):
        if not event.is_published and request.env.user.share:
            return request.redirect(EVENTS_URL)

        if not event.can_access_from_current_website():
            website = event.website_id
            website._force()
            slug = request.env["ir.http"]._slug
            return request.redirect(f"/event/{slug(event)}")

        values = self.get_event_page_values(event.sudo())
        return request.render("website_event_compassion.event_page", values)

    def get_event_page_values(self, event):
        """
        Processes the registration form and gets the values used by the website to
        render the event page.
        :param event: crm.event.compassion record to render
        :return: dict: values for the event website template
        """
        titles = request.env["res.partner.title"].sudo().search([])
        relation_types = (
            request.env["event.registration"]
            .sudo()
            .translate_selection_strings("emergency_relation_type")
        )
        # German writes the day with a dot: "10. April 2027"
        lang = event.env.lang or "en_US"
        date_pattern = "d. MMMM yyyy" if lang.startswith("de") else "dd MMMM yyyy"
        return {
            "event": event,
            "start_date": event.get_date("start_date", date_pattern),
            "end_date": event.get_date("end_date", date_pattern),
            "additional_title": _("- Registration"),
            "titles": titles,
            "relation_types": relation_types,
            # Visitors cannot read the theme (ir.module.module)
            "muskathlon_theme": request.website.sudo().theme_id.name
            == "theme_muskathlon",
            "main_object": event,
        }

    ###################################################
    # Methods for the participant page and the donation
    ###################################################
    @staticmethod
    def _get_registration(registration_slug):
        """Visitors have no read access on registrations (T3569), so the URL
        is not a model() converter, which reads the record as the visitor.
        The pages only show the fields their templates print.
        """
        registration_id = request.env["ir.http"]._unslug(registration_slug)[1]
        return request.env["event.registration"].sudo().browse(registration_id).exists()

    @http.route(
        [
            "/event/<model('crm.event.compassion'):event>/<string:registration>",
        ],
        auth="public",
        website=True,
        sitemap=sitemap_participants,
    )
    def participant_details(self, event, registration, **kwargs):
        """
        :param event: the event record
        :param registration: the registration slug
        :return:the rendered page
        """
        registration = self._get_registration(registration)
        if not event.is_published or not registration.is_published:
            return request.redirect(EVENTS_URL)
        if not registration.can_access_from_current_website():
            website = registration.website_id
            website._force()
            slug = request.env["ir.http"]._slug
            return request.redirect(f"/event/{slug(event)}/{slug(registration)}")
        values = self.get_participant_page_values(event, registration)
        return request.render(values["website_template"], values)

    def get_participant_page_values(self, event, registration):
        """
        Gets the values used by the website to render the participant page.
        :param event: crm.event.compassion record to render
        :param kwargs: request arguments
        :return: dict: values for the event website template
        """
        return {
            "event": event,
            "registration": registration,
            "main_object": registration,
            "website_template": "website_event_compassion.participant_page",
        }

    @http.route(
        [
            "/event/registration/<int:registration_id>/photo",
            "/event/registration/<int:registration_id>/photo/<int:width>x<int:height>",
        ],
        type="http",
        auth="public",
        website=True,
        sitemap=False,
    )
    def registration_photo(self, registration_id, width=0, height=0, **kwargs):
        registration = (
            request.env["event.registration"].sudo().browse(registration_id).exists()
        )
        if not registration.is_published:
            raise NotFound()
        # The picture is stored as uploaded for the staff (T3630): the public
        # never gets more than this size. A resized copy has no metadata (GPS
        # position...); pictures within the size are served as stored, as
        # before T3630.
        return (
            request.env["ir.binary"]
            ._get_image_stream_from(
                registration,
                "profile_picture",
                filename="profile_picture",
                width=min(width or PUBLIC_PHOTO_MAX_SIZE, PUBLIC_PHOTO_MAX_SIZE),
                height=min(height or PUBLIC_PHOTO_MAX_SIZE, PUBLIC_PHOTO_MAX_SIZE),
            )
            .get_response()
        )

    @http.route(
        "/event/<model('crm.event.compassion'):event>/<string:registration>"
        "/donation",
        type="http",
        auth="public",
        methods=["POST"],
        website=True,
        sitemap=False,
    )
    def event_donation(self, event, registration, amount, **post):
        """
        Use the cart of the website to process the donation.
        Force the price of the order line to make sure it reflects the selected
        amount for donation.
        :param event: the event record
        :param registration: the registration slug
        :param amount: the donation amount
        :param post: the post request
        :return: the rendered page
        """
        registration = self._get_registration(registration)
        if not event.is_published or not registration.is_published:
            return request.redirect(EVENTS_URL)
        sale_order = request.website.sale_get_order(force_create=True).sudo()
        if sale_order.state != "draft":
            request.session["sale_order_id"] = None
            sale_order = request.website.sale_get_order(force_create=True).sudo()
        else:
            # clear existing lines t prevent retaining abandoned donations
            sale_order.order_line.unlink()

        product_id = event.odoo_event_id.donation_product_id.id
        sale_order.add_donation(product_id, amount, registration_id=registration.id)
        return request.redirect("/shop/checkout?express=1")


class WebsiteSaleEventDonation(WebsiteSale):
    @http.route(
        ["/shop/confirmation"],
        type="http",
        auth="public",
        website=True,
        sitemap=False,
    )
    def shop_payment_confirmation(self, **post):
        """Show a Compassion-aligned thank-you page for event donations,
        instead of the sales-oriented /shop/confirmation page.
        """
        sale_order_id = request.session.get("sale_last_order_id")
        if sale_order_id:
            order = request.env["sale.order"].sudo().browse(sale_order_id)
            registration = order.order_line.mapped("registration_id")
            if registration:
                tx = order.get_portal_last_transaction()
                if order.state in ("sale", "done") or (
                    tx and tx.state in ("authorized", "done")
                ):
                    return request.render(
                        "website_event_compassion.event_donation_successful",
                        {
                            "order": order,
                            "registration": registration[:1],
                        },
                    )
        return super().shop_payment_confirmation(**post)
