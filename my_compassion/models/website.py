##############################################################################
#
#    Copyright (C) 2026 Compassion CH (http://www.compassion.ch)
#    @author: Noé Berdoz <nberdoz@compassion.ch>
#
#    The licence is in the file __manifest__.py
#
##############################################################################
import logging

from odoo import api, fields, models
from odoo.http import request

_logger = logging.getLogger(__name__)

try:
    import phonenumbers
except ImportError:
    phonenumbers = None

PORTAL_DISABLED_VIEW_KEYS = [
    "website.footer_custom",
    "website.header_search_box",
    "website.header_text_element",
    "website.header_call_to_action",
    "website_sale.template_header_default",
]

PORTAL_REMOVED_MENU_URLS = ["/", "/shop", "/jobs", "/contactus"]


class Website(models.Model):
    _inherit = "website"

    is_my_compassion = fields.Boolean(
        "MyCompassion Website",
        help="This website runs the MyCompassion sponsor portal. A"
        " multi-company instance flags one website per country.",
    )
    data_change_notification_email = fields.Char(
        "Data Change Notification Email",
        help="Recipient of partner data-change notifications from the portal."
        " Defaults to the company email when empty.",
    )
    my2_letter_language_ids = fields.Many2many(
        "res.lang.compassion",
        string="Letter Languages",
        help="Languages a sponsor can pick when writing a letter. Leave empty"
        " to hide the choice: the language is then detected from the text.",
    )
    my2_letter_reminder = fields.Html(
        "Letter Reminder",
        translate=True,
        help="Shown in a popup when a sponsor opens the letter page. Leave empty"
        " for no popup.",
    )
    sponsor_child_url = fields.Char(
        "Sponsor a Child URL",
        help="Where 'See more children' sends people when the child they chose"
        " was taken, e.g. the country's own website. Empty: MyCompassion's own"
        " list of children.",
    )
    my2_min_donation_amount = fields.Float(
        "Minimum Donation to a Fund",
        default=5.0,
        help="Smallest amount, in the currency of the website's company, a"
        " visitor may give to a fund. A donor with an account may give every"
        " suggested amount, and a custom one from the smaller of this and the"
        " fund's lowest suggestion. Card testers try stolen cards with tiny"
        " payments on public donation pages.",
    )
    my2_max_payment_attempts_per_ip = fields.Integer(
        "Visitor Payment Attempts per IP",
        default=10,
        help="Payments visitors may start on this website from one IP address"
        " within the window below, all carts and sessions together; 0 for no"
        " limit. Card testers try stolen cards one after the other on public"
        " donation pages.",
    )
    my2_payment_attempts_window = fields.Integer(
        "Visitor Payment Attempts Window (minutes)",
        default=60,
        help="The window of the visitor payment attempts per IP address.",
    )
    my2_duplicate_review_user_id = fields.Many2one(
        "res.users",
        "Possible Duplicates Reviewer",
        domain=[("share", "=", False)],
        help="Gets a to-do when a visitor's sponsorship, made with the email of"
        " a known donor, is confirmed. The visitor always gets a new contact,"
        " never the donor's: this person checks whether it is the same donor."
        " The first website of the company with a reviewer is used. When none"
        " has one, only a note is left on the new contact.",
    )
    # Each value names a strategy of compassion.child: the list is ordered by
    # its method _my2_children_order_<value> (see _my2_available_children).
    # A module adds a strategy with selection_add (and
    # ondelete={"<value>": "set default"}, the field being required) plus
    # that one method.
    my2_child_list_order = fields.Selection(
        [
            ("waiting", "Longest waiting first"),
            ("mix_countries", "Mix countries"),
        ],
        string="Child List Order",
        required=True,
        default="waiting",
        help="Order of the children waiting for a sponsor on the MyCompassion"
        " list. Longest waiting first: the children who have been waiting the"
        " longest come first. Mix countries: the longest-waiting child of each"
        " country first, then the second of each country, and so on.",
    )

    def _my2_phone_placeholder(self):
        """Example number in the website country's format: +46 70 123 45 67."""
        country = self.company_id.country_id
        if phonenumbers and country:
            example = phonenumbers.example_number_for_type(
                country.code, phonenumbers.PhoneNumberType.MOBILE
            )
            if example:
                return phonenumbers.format_number(
                    example, phonenumbers.PhoneNumberFormat.INTERNATIONAL
                )
        return f"+{country.phone_code}" if country.phone_code else ""

    def _my2_international_phone(self, number):
        """The number with the website country's calling code when typed
        without one (T3771: sponsors type "070…" as often as "+46 70…")."""
        number = (number or "").strip()
        if number.startswith("00"):
            number = f"+{number[2:]}"
        country = self.company_id.country_id
        if not number or number.startswith("+") or not country.phone_code:
            return number
        if phonenumbers:
            try:
                parsed = phonenumbers.parse(number, country.code)
                if phonenumbers.is_possible_number(parsed):
                    return phonenumbers.format_number(
                        parsed, phonenumbers.PhoneNumberFormat.INTERNATIONAL
                    )
            except phonenumbers.NumberParseException:
                pass
        return f"+{country.phone_code} {number}"

    def sale_get_order(self, force_create=False):
        """Each cart stays on its website. The websites of a domain share the
        session (and /my2 resolves to MyCompassion on any domain), so its
        cart may come from another website:

        - on a MyCompassion website, only a draft cart of this website (and
          its company) is the cart; a cart set aside by another website
          (my2_sale_order_id) comes back when the session holds none;
        - another website never takes a MyCompassion cart: it sets it aside
          under its own session key - out of reach of website_sale, which
          reads sale_order_id directly (e.g. to merge an abandoned cart) -
          and starts its own cart if asked to.
        """
        if request:
            session = request.session
            order = (
                self.env["sale.order"]
                .sudo()
                .browse(session.get("sale_order_id"))
                .exists()
            )
            if self.is_my_compassion:
                if order and not self._my2_is_own_cart(order):
                    session.pop("sale_order_id", None)
                    session.pop("website_sale_cart_quantity", None)
                    order = order.browse()
                set_aside = (
                    self.env["sale.order"]
                    .sudo()
                    .browse(session.pop("my2_sale_order_id", None))
                    .exists()
                )
                if not order and set_aside and self._my2_is_own_cart(set_aside):
                    session["sale_order_id"] = set_aside.id
                    session["website_sale_cart_quantity"] = set_aside.cart_quantity
            elif order.website_id.is_my_compassion:
                session["my2_sale_order_id"] = session.pop("sale_order_id")
                session.pop("website_sale_cart_quantity", None)
        return super().sale_get_order(force_create=force_create)

    def _my2_is_own_cart(self, order):
        """Whether order is a draft cart of this website and its company."""
        return (
            order.website_id == self
            and order.company_id == self.company_id
            and order.state == "draft"
        )

    def _my2_fund_minimum(self, product):
        """The smallest amount the current user may give to product, a fund,
        on this website. For a visitor, my2_min_donation_amount: card testers
        try stolen cards with tiny payments on public donation pages. For a
        donor with an account (signup is open too), the smaller of that and
        the fund's lowest suggestion: every suggestion stays theirs, a custom
        amount does not go below it. None for a gift."""
        self.ensure_one()
        if product.my_compassion_donation_type != "fund":
            return 0.0
        minimum = self.my2_min_donation_amount
        if self.env.user._is_public():
            return minimum
        suggested = [a for _key, a in self._my2_suggested_amounts(product) if a > 0]
        return min([minimum, *suggested])

    def _my2_amount_bounds(self, product):
        """(minimum, maximum) of what the current user may give to product on
        this website, the maximum None when there is none: a fund's minimum
        (_my2_fund_minimum), a gift's limits (gift.threshold.settings, in the
        currency of the website's company)."""
        self.ensure_one()
        if product.my_compassion_donation_type == "gift":
            limits = product.get_donation_limits(
                self.company_id.sudo(), self.env.user.partner_id
            )
            return limits.get("min_amount") or 0.0, limits.get("max_amount") or None
        return self._my2_fund_minimum(product), None

    def _my2_offered_suggestions(self, product):
        """The suggested amounts the donation form offers the current user for
        product, as [(key, amount)]: the positive ones within
        _my2_amount_bounds - one offered, then refused, would leave the donor
        on the form."""
        minimum, maximum = self._my2_amount_bounds(product)
        return [
            (key, amount)
            for key, amount in self._my2_suggested_amounts(product)
            if amount > 0
            and amount >= minimum
            and (maximum is None or amount <= maximum)
        ]

    @staticmethod
    def _my2_suggested_amounts(product):
        return [
            ("low", product.my_compassion_donation_amount_low),
            ("medium", product.my_compassion_donation_amount_medium),
            ("high", product.my_compassion_donation_amount_high),
        ]

    def _my2_offers_payment_method(self, code):
        """Whether a published payment provider of the website's company offers
        the payment method ``code`` (e.g. "blik"): its logo is then shown
        under the Pay button."""
        self.ensure_one()
        return bool(
            self.env["payment.provider"]
            .sudo()
            .search_count(
                [
                    ("company_id", "=", self.company_id.id),
                    ("state", "in", ("enabled", "test")),
                    ("is_published", "=", True),
                    ("payment_method_ids.code", "=", code),
                ],
                limit=1,
            )
        )

    def _my2_uses_compassion_theme(self):
        """Whether the website uses the theme required by the branded templates.

        Read as superuser because public visitors may lack access to modules.
        """
        self.ensure_one()
        return self.sudo().theme_id.name == "theme_compassion_2025"

    def _my2_donation_products(self, domain=None, order=None):
        """The donation products (funds and gifts) the website's company
        publishes, in sudo.

        Their activation, suggested amounts and currency are per company, read
        in env.company: that is the donor's own company when the website's
        company is not one of theirs (website's _frontend_pre_dispatch). Read
        in the website's company instead, the company of the cart; sudo, as
        such a donor may not read in it, so the domain is the gate: activated
        in the website's company, and shared, of that company or of a parent
        company, as the product multi-company rule (which sudo skips) allows.
        """
        self.ensure_one()
        return (
            self.env["product.template"]
            .sudo()
            .with_company(self.company_id)
            .search(
                [
                    ("activate_for_my_compassion", "=", True),
                    *self.env["product.template"]._check_company_domain(
                        self.company_id
                    ),
                    *(domain or []),
                ],
                order=order,
            )
        )

    @api.model
    def get_current_website(self, fallback=True):
        # On the MyCompassion portal routes (/my2 and localized /<lang>/my2),
        # resolve to a MyCompassion website so the portal theme applies even
        # when the page is reached from another website's link or domain. The
        # domain-matched website wins when it is itself a MyCompassion site
        # (multi-company instances run one per country); anything else falls
        # back to the default MyCompassion website.
        if request:
            path_parts = [p for p in request.httprequest.path.split("/") if p]
            is_my2_route = bool(path_parts) and (
                path_parts[0] == "my2"
                or (len(path_parts) > 1 and path_parts[1] == "my2")
            )
            if is_my2_route:
                domain_website = self.browse(
                    self.sudo()._get_current_website_id(
                        request.httprequest.host, fallback=False
                    )
                )
                if domain_website and domain_website.sudo().is_my_compassion:
                    return domain_website
                target_website = self.env.ref(
                    "my_compassion.my2_website", raise_if_not_found=False
                )
                if target_website:
                    return target_website
        return super().get_current_website(fallback=fallback)

    @api.model_create_multi
    def create(self, vals_list):
        websites = super().create(vals_list)
        websites.filtered("is_my_compassion")._configure_my_compassion_portal()
        return websites

    def write(self, vals):
        res = super().write(vals)
        if vals.get("is_my_compassion"):
            self.filtered("is_my_compassion")._configure_my_compassion_portal()
        return res

    def _configure_my_compassion_portal(self):
        """Idempotently enforce the website state the portal needs, the same state a
        hand-configured instance ends up with: no stock navbar menus, no
        stock footer/header option views competing with the theme, and the
        portal views bound to `my_compassion.my2_website` copied to the website
        when it uses theme_compassion_2025 (`_copy_my2_website_views`).
        """
        if not self:
            return
        view_obj = self.env["ir.ui.view"].sudo().with_context(active_test=False)
        generic_views = view_obj.search(
            [
                ("website_id", "=", False),
                "|",
                ("key", "in", PORTAL_DISABLED_VIEW_KEYS),
                ("key", "=like", "website.template_footer_%"),
            ]
        )
        for website in self:
            menus = (
                self.env["website.menu"]
                .sudo()
                .search(
                    [
                        ("website_id", "=", website.id),
                        ("url", "in", PORTAL_REMOVED_MENU_URLS),
                    ]
                )
            )
            if menus:
                _logger.info(
                    "Portal website %s: removing stock menus %s",
                    website.id,
                    menus.mapped("url"),
                )
                menus.unlink()
            specific_by_key = {
                view.key: view
                for view in view_obj.search(
                    [
                        ("key", "in", generic_views.mapped("key")),
                        ("website_id", "=", website.id),
                    ]
                )
            }
            for view in generic_views:
                specific = specific_by_key.get(view.key)
                if specific:
                    if specific.active:
                        specific.active = False
                        _logger.info(
                            "Portal website %s: archived view %s",
                            website.id,
                            view.key,
                        )
                elif view.active:
                    # Copy-on-write: creates an archived per-website copy,
                    # leaving the generic view (and other websites) untouched.
                    view.with_context(website_id=website.id).write({"active": False})
                    _logger.info(
                        "Portal website %s: disabled view %s (new archived copy)",
                        website.id,
                        view.key,
                    )
        self._copy_my2_website_views()

    @api.model
    def _my2_bound_views(self):
        """The views of this module bound to `my_compassion.my2_website`, not
        the copy-on-write ones of that website."""
        view_obj = self.env["ir.ui.view"].sudo().with_context(active_test=False)
        my2_website = self.env.ref(
            "my_compassion.my2_website", raise_if_not_found=False
        )
        if not my2_website:
            return view_obj
        return view_obj.search(
            [
                ("website_id", "=", my2_website.id),
                ("key", "=like", "my_compassion.%"),
            ],
            order="id",
        ).filtered(lambda v: v.xml_id == v.key)

    @api.model
    def _translate_my2_view_copies(self, langs, overwrite=False, terms=None):
        """Give the copies of the portal views the translations of the original.

        Odoo does it for the website copies of the views shared by every
        website, not for those of a view bound to one. As there, a term already
        translated on the copy is kept unless overwrite is set.

        :param langs: codes of the languages to translate
        :param terms: only these terms, as (view key, language code, English
            term) tuples; every term by default
        """
        field = self.env["ir.ui.view"]._fields["arch_db"]

        def translations(values, lang):
            """{English term: term in lang}, pending changes included."""
            english = values.get("_en_US", values["en_US"])
            value = values.get(f"_{lang}", values.get(lang, english))
            dictionary = field.get_translation_dictionary(english, {lang: value})
            return {term: by_lang[lang] for term, by_lang in dictionary.items()}

        for view in self._my2_bound_views():
            original = field._get_stored_translations(view) or {}
            view_langs = (set(langs) & original.keys()) - {"en_US"}
            copies = view.search(
                [
                    ("key", "=", view.key),
                    ("website_id", "!=", view.website_id.id),
                    ("website_id.is_my_compassion", "=", True),
                ]
            )
            for copy in copies if view_langs else ():
                stored = field._get_stored_translations(copy)
                if not stored:
                    continue
                updates = {}
                for lang in view_langs:
                    source = translations(original, lang)
                    updates[lang] = {
                        term: source[term]
                        for term, value in translations(stored, lang).items()
                        if source.get(term, value) != value
                        and (overwrite or value == term)
                        and (terms is None or (view.key, lang, term) in terms)
                    }
                updates = {lang: new for lang, new in updates.items() if new}
                if updates:
                    copy.update_field_translations(
                        "arch_db", updates, source_lang="en_US"
                    )

    def _copy_my2_website_views(self):
        """Copy the portal views to websites that use theme_compassion_2025.

        The login, signup, password, contact and child protection views use
        components that the theme installs for each website.

        Each copy keeps the view's key, so a module update refreshes it like
        a copy-on-write view, as long as it was not edited in the website
        builder. The views of other modules bound to
        `my_compassion.my2_website` (e.g. a country's) are not copied.
        """
        bound_views = self._my2_bound_views()
        my2_website = bound_views.website_id
        if not my2_website:
            return
        view_obj = self.env["ir.ui.view"].sudo().with_context(active_test=False)
        for website in self - my2_website:
            if not website._my2_uses_compassion_theme():
                _logger.info(
                    "Portal website %s: view copies require theme_compassion_2025",
                    website.id,
                )
                continue
            copied = set(
                view_obj.search(
                    [
                        ("key", "in", bound_views.mapped("key")),
                        ("website_id", "=", website.id),
                    ]
                ).mapped("key")
            )
            for view in bound_views.filtered(lambda v, c=copied: v.key not in c):
                parent = view.inherit_id
                if parent:
                    # Prefer the website's own version of the parent.
                    parent = (
                        view_obj.search(
                            [
                                ("key", "=", parent.key),
                                ("website_id", "in", (False, website.id)),
                            ],
                            order="website_id",
                            limit=1,
                        )
                        or parent
                    )
                view.with_context(no_cow=True).copy(
                    {
                        "key": view.key,
                        "website_id": website.id,
                        "inherit_id": parent.id,
                    }
                )
                _logger.info("Portal website %s: copied view %s", website.id, view.key)
