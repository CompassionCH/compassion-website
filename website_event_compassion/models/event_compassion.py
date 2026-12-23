##############################################################################
#
#    Copyright (C) 2018 Compassion CH (http://www.compassion.ch)
#    @author: Emanuel Cino <ecino@compassion.ch>
#
#    The licence is in the file __manifest__.py
#
##############################################################################
import json
from datetime import timedelta

from babel import Locale
from lxml import html

from odoo import _, api, fields, models
from odoo.http import request
from odoo.tools import float_is_zero, is_html_empty
from odoo.tools.translate import html_translate

from .event_event import TRIP_LANGUAGES


class EventCompassion(models.Model):
    _name = "crm.event.compassion"
    _inherit = [
        "crm.event.compassion",
        "website.published.multi.mixin",
        "translatable.model",
        "website.seo.metadata",
        "website.cover_properties.mixin",
    ]

    name = fields.Char(translate=True)
    website_description = fields.Html(
        "Page text",
        translate=html_translate,
        sanitize=False,
        help="Main text of the event page, shown next to the information list.",
    )
    website_intro = fields.Html(
        "Banner text",
        translate=html_translate,
        sanitize=False,
        help="Short introduction shown in the banner, under the event dates.",
    )
    website_id = fields.Many2one("website", default=1)
    picture_1 = fields.Image("Banner image", attachment=True)
    website_image = fields.Char(compute="_compute_website_image")
    website_side_info = fields.Html(
        string="Information list",
        translate=html_translate,
        sanitize=False,
        help="One line per item, as 'Label: value', for instance "
        "'Flights: Not included'. On trip pages these lines follow the ones "
        "added automatically (date, number of participants, languages, "
        "registration closure, travel costs, fundraising goal and deposit).",
    )
    is_trip = fields.Boolean(related="event_type_id.is_trip")
    trip_type_id = fields.Many2one("event.trip.type", "Type of Trip", readonly=False)
    # Per-trip texts pulled into the event communication rules, so that the same
    # rule can serve any trip without editing its template.
    trip_welcome_text = fields.Html(
        string="Welcome sentence", translate=True, sanitize=False
    )
    trip_flight_info = fields.Html(
        string="Recommended flights", translate=True, sanitize=False
    )
    trip_vaccination_info = fields.Html(
        string="Vaccination information", translate=True, sanitize=False
    )
    trip_visa_info = fields.Html(
        string="Visa information", translate=True, sanitize=False
    )
    event_type_id = fields.Many2one(
        "event.type",
        "Registration Template",
        # Avoids selecting generic events
        domain=[("id", ">", 1)],
        readonly=False,
    )
    odoo_event_id = fields.Many2one("event.event", readonly=False, ondelete="cascade")
    registrations_ended = fields.Boolean(compute="_compute_registrations_ended")
    registration_ids = fields.One2many(
        "event.registration",
        "compassion_event_id",
        "Event registrations",
        readonly=False,
    )
    amount_objective = fields.Monetary(compute="_compute_amount_raised")
    amount_raised = fields.Monetary(compute="_compute_amount_raised")
    amount_raised_percents = fields.Monetary(compute="_compute_amount_raised")

    def _compute_registrations_ended(self):
        for event in self:
            event.registrations_ended = fields.Datetime.now() > event.end_date

    def _compute_website_url(self):
        slug = self.env["ir.http"]._slug
        for event in self:
            event.website_url = f"/event/{slug(event)}"

    def _compute_website_image(self):
        for event in self:
            event.website_image = request.website.image_url(
                event, "picture_1", size=self.env.context.get("image_size")
            )

    def _default_website_meta(self):
        default_meta = super()._default_website_meta()
        default_meta["default_opengraph"].update(
            {
                "og:image": self.website_image,
            }
        )
        default_meta["default_twitter"].update(
            {"twitter:image": self.with_context(image_size="300x300").website_image}
        )
        return default_meta

    def get_side_info_lines(self):
        """Split the information list typed by the Trip Planner into
        (label, value) pairs for the event page. Each paragraph, list item or
        line break is one line, split on its first colon; a line without a
        colon comes back with an empty label.
        """
        self.ensure_one()
        if is_html_empty(self.website_side_info):
            return []
        root = html.fromstring(f"<div>{self.website_side_info}</div>")
        for br in root.iter("br"):
            br.tail = "\n" + (br.tail or "")
        for block in root.iter("p", "li", "div", "h1", "h2", "h3", "h4", "h5", "h6"):
            block.tail = "\n" + (block.tail or "")
        lines = []
        for line in root.text_content().splitlines():
            line = " ".join(line.split())
            if not line:
                continue
            label, sep, value = line.partition(":")
            lines.append((label.strip(), value.strip()) if sep else ("", line))
        return lines

    def get_single_room_price(self):
        """Price of the single room supplement as shown on the registration
        form ("CHF 200.–"), or False when the event charges no single room:
        the option is then hidden from the form.
        """
        self.ensure_one()
        single_room = self.env.ref(
            "website_event_compassion.product_template_single_room"
        )
        ticket = self.sudo().odoo_event_id.event_ticket_ids.filtered(
            lambda t: t.product_id.product_tmpl_id == single_room and t.price > 0
        )[:1]
        if not ticket:
            return False
        return self._format_page_amount(ticket.price)

    def _format_page_amount(self, price):
        """Amount as written on the trip page: "CHF 200.–", or "CHF 150.50"
        when it has cents."""
        currency = self.sudo().company_id.currency_id
        if float_is_zero(price % 1, precision_digits=2):
            amount = f"{int(round(price))}.–"
        else:
            amount = f"{price:.2f}"
        # Non-breaking space: the amount never wraps away from its currency.
        if currency.position == "after":
            return f"{amount}\u00a0{currency.symbol}"
        return f"{currency.symbol}\u00a0{amount}"

    def get_info_lines(self):
        """Lines of the information list that come from the trip's setup, in
        the order of the page, after the event date. A line without a value is
        left out.
        :return: list of (label, value, note) tuples; note may be empty
        """
        self.ensure_one()
        odoo_event = self.sudo().odoo_event_id
        lines = []
        if not odoo_event:
            return lines
        seats_min = odoo_event.seats_min
        seats_max = odoo_event.seats_limited and odoo_event.seats_max
        if seats_min and seats_max and seats_min != seats_max:
            participants = _("%(min)s to %(max)s", min=seats_min, max=seats_max)
        elif seats_max:
            participants = (
                str(seats_max)
                if seats_min == seats_max
                else _("Up to %(max)s", max=seats_max)
            )
        elif seats_min:
            participants = _("From %(min)s", min=seats_min)
        else:
            participants = ""
        lines.append((_("Number of participants"), participants, ""))
        lines.append((_("Languages"), self._get_trip_languages(odoo_event), ""))
        deadline = odoo_event.registration_deadline
        lines.append(
            (_("Registration closure"), deadline and deadline.strftime("%d.%m.%Y"), "")
        )
        # The deposit is the registration ticket, invoiced at registration;
        # the trip price is invoiced later. The travel cost is both together.
        deposit_product = self.env.ref("event_product.product_product_event")
        deposit = odoo_event.event_ticket_ids.filtered(
            lambda t: t.product_id == deposit_product and t.price > 0
        )[:1]
        today = fields.Date.context_today(self)
        travel = odoo_event._get_trip_price_ticket(today)
        lines.append(
            (
                _("Travel cost"),
                travel.price > 0
                and self._format_page_amount(travel.price + deposit.price),
                travel.price > 0 and self._get_early_bird_note(travel, deposit),
            )
        )
        if odoo_event.fundraising and odoo_event.participants_amount_objective > 0:
            lines.append(
                (
                    _("Fundraising goal"),
                    self._format_page_amount(odoo_event.participants_amount_objective),
                    _("per participant"),
                )
            )
        lines.append(
            (
                _("Deposit"),
                deposit and self._format_page_amount(deposit.price),
                _("non-refundable"),
            )
        )
        return [line for line in lines if line[1]]

    def _get_early_bird_note(self, travel, deposit):
        """While an early price runs (a trip-price ticket with an end date,
        followed by a later one), say until when and what it costs after.
        :return: the note, or "" when no later price follows
        """
        if not travel.end_sale_datetime:
            return ""
        early_end = travel.event_id._local_date(travel.end_sale_datetime)
        later = travel.event_id._get_trip_price_ticket(early_end + timedelta(days=1))
        if not later or later == travel or later.price <= 0:
            return ""
        return _(
            "until %(date)s, then %(price)s",
            date=early_end.strftime("%d.%m.%Y"),
            price=self._format_page_amount(later.price + deposit.price),
        )

    def get_page_info_lines(self):
        """All lines of the event page's information list after the date: the
        calculated ones, then, on trips, the ones typed by the Trip Planner.
        Other events (Muskathlon) show their side info as free HTML instead.
        :return: list of (label, value, note) tuples
        """
        lines = self.get_info_lines()
        if self.type == "tour":
            lines += [(label, value, "") for label, value in self.get_side_info_lines()]
        return lines

    def _get_trip_languages(self, odoo_event):
        """Languages of the trip, named in the page language."""
        page_lang = self.env.context.get("lang") or "en_US"
        langs = odoo_event.website_language_ids.sorted(
            lambda lang: TRIP_LANGUAGES.index(lang.code)
            if lang.code in TRIP_LANGUAGES
            else len(TRIP_LANGUAGES)
        )
        names = [
            Locale.parse(lang.code).get_language_name(Locale.parse(page_lang))
            for lang in langs
        ]
        return ", ".join(name[:1].upper() + name[1:] for name in names)

    def _compute_amount_raised(self):
        for event in self:
            amount_raised = 0
            amount_objective = 0

            for registration in event.sudo().registration_ids.filtered(
                lambda r: r.state in ("draft", "open", "done")
            ):
                amount_raised += registration.amount_raised
                amount_objective += registration.amount_objective

            event.amount_raised = amount_raised
            event.amount_objective = amount_objective
            event.amount_raised_percents = int(
                amount_raised * 100 / (amount_objective or 1)
            )

    def open_registrations(self):
        """
        This will create an event.event record and link it to the Compassion
        Event. It's useful for adding participants and managing e-mails
        and participant list.
        :return: action opening the wizard
        """
        if not self.odoo_event_id:
            return {
                "name": "Open event registrations",
                "type": "ir.actions.act_window",
                "view_mode": "form",
                "res_model": "crm.event.compassion.open.wizard",
                "context": self.env.context,
                "target": "new",
            }

    def open_participants(self):
        return {
            "name": "Manage participants",
            "type": "ir.actions.act_window",
            "view_mode": "kanban,list,form,calendar,graph",
            "res_model": "event.registration",
            "domain": [("event_id", "=", self.odoo_event_id.id)],
            "context": self.with_context(
                default_compassion_event_id=self.id,
                default_event_type_id=self.event_type_id.id,
                default_trip_type_id=self.trip_type_id.id,
                default_event_id=self.odoo_event_id.id,
                default_amount_objective=self.odoo_event_id.participants_amount_objective,
            ).env.context,
            "target": "current",
        }

    def manage_event_registration(self):
        return {
            "name": "Manage event registration",
            "type": "ir.actions.act_window",
            "view_mode": "form",
            "res_model": "event.event",
            "res_id": self.odoo_event_id.id,
        }

    @api.model
    def past_event_action(self):
        """Switch partners to "attended" after the event ended"""
        for event in self:
            if event.registrations_ended:
                participants = self.env["event.registration"].search(
                    [("event_id", "=", event.odoo_event_id.id)]
                )
                participants.past_event_action()

    def write(self, vals):
        if vals.get("picture_1"):
            vals["cover_properties"] = json.dumps(
                {
                    "background_image": vals["picture_1"],
                }
            )
        return super().write(vals)

    @api.onchange("event_type_id")
    def onchange_event_type_id(self):
        if self.event_type_id.compassion_event_type:
            self.type = self.event_type_id.compassion_event_type

    def _is_peer_to_peer(self):
        """The participants of a trip with fundraising raise funds on their page."""
        return (
            super()._is_peer_to_peer()
            or self.odoo_event_id.fundraising
            or bool(
                self.env["event.event"].search_count(
                    [("compassion_event_id", "=", self.id), ("fundraising", "=", True)],
                    limit=1,
                )
            )
        )
