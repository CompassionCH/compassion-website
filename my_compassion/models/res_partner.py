import logging
from datetime import timedelta

from markupsafe import Markup

from odoo import SUPERUSER_ID, _, fields, models
from odoo.exceptions import UserError
from odoo.tools import escape_psql

_logger = logging.getLogger(__name__)

# Days after which a donor left with the placeholder name and nothing else
# (an abandoned email step) is archived.
ABANDONED_DONOR_DAYS = 30


class Partner(models.Model):
    _inherit = "res.partner"

    # Stands in for the sponsor's name between the fast-checkout payment and
    # the moment their real name is known. Deliberately not name-shaped: it
    # must never read as a real name, nor fuzzy-match one in res.partner.match.
    # A single token also keeps payment_utils.split_partner_name from raising.
    MY2_PLACEHOLDER_NAME = "(pending)"

    my2_name_placeholder = fields.Boolean(
        string="Name is a placeholder",
        readonly=True,
        copy=False,
        help="The partner was created by a fast checkout or a visitor's"
        " donation before its donor or sponsor gave their name. Everything that"
        " greets them by name waits for a real name to clear this flag.",
    )

    my2_email_unverified = fields.Boolean(
        string="Email not verified",
        readonly=True,
        copy=False,
        help="The partner was created from an email a visitor typed (a donation"
        " without an account, a fast checkout), which nobody has verified. Signup"
        " never links an account to it; giving a name does not change that.",
    )

    my2_duplicate_flagged = fields.Boolean(
        string="Flagged as a possible duplicate",
        readonly=True,
        copy=False,
        help="The staff were told that a visitor used the email of a known"
        " donor for this partner. They are told once.",
    )

    # True if partner has ever been a sponsor.
    is_sponsor = fields.Boolean(
        compute="_compute_is_sponsor", search="_search_is_sponsor", compute_sudo=True
    )

    # True if partner has been a sponsor but is not currently sponsoring a child.
    is_ex_sponsor = fields.Boolean(compute="_compute_is_ex_sponsor", compute_sudo=True)

    # True if the partner has ever made a donation
    is_donor = fields.Boolean(compute="_compute_is_donor", compute_sudo=True)
    # True if the partner can write a letter to a sponsored child
    is_writer = fields.Boolean(
        string="Is letter writer",
        compute="_compute_is_writer",
        compute_sudo=True,
    )

    user_login = fields.Char(
        string="MyCompassion login",
        compute="_compute_user_login",
        inverse="_inverse_user_login",
        tracking=True,
    )

    def _my2_replace_placeholder_name(self, firstname, lastname):
        """Write a sponsor's real name over their fast-checkout placeholder.

        It also releases whatever was held back while the name was a
        placeholder, as a real name written on the partner another way does
        (see write). Called from the payment notification handler and from
        the post-payment details form.

        A partner whose name is already real is never touched, so a late
        payment notification can never overwrite what the sponsor typed.

        :return: the partners that were actually renamed.
        """
        updated = self.env["res.partner"]
        for partner in self:
            if not partner.my2_name_placeholder or not (firstname or lastname):
                continue
            partner.sudo().write(
                {
                    "firstname": firstname or False,
                    "lastname": lastname or False,
                    "my2_name_placeholder": False,
                }
            )
            updated |= partner
        updated._my2_on_placeholder_name_replaced()
        return updated

    def _my2_flag_possible_duplicate(self, company):
        """Tell the staff that this visitor-made partner may be a known donor.

        A public signup always gets a new partner (see
        new.sponsorship.wizard.finish_sponsorship), even when its email is
        already the one of a donor. Nothing is said to the visitor and
        nothing is merged: an email someone typed proves nothing, so a
        person checks it. The note stays on the partner. The to-do goes to
        the reviewer of a website of the company, if one has a reviewer.

        Called once the signup is confirmed and the sponsor has a real name
        (recurring.contract._my2_on_signup_confirmed), so an abandoned
        checkout asks nothing of the staff. It runs inside payment
        notification handling and contract validation, like the portal
        invitation, so it must never break them; and as the superuser, so
        the note is not written by the website's public user.
        """
        self.ensure_one()
        if (
            not self.my2_email_unverified
            or self.my2_duplicate_flagged
            or not self.email_normalized
        ):
            return
        partner = self.with_user(SUPERUSER_ID)
        try:
            with partner.env.cr.savepoint():
                partner._my2_post_possible_duplicate(company)
        except Exception:
            _logger.error(
                "Could not flag partner %s as a possible duplicate.",
                self.id,
                exc_info=True,
            )

    def _my2_known_donors(self, company):
        """The verified partners of this company (or of none) who have the
        email of this visitor-made partner: the donors it may be a
        duplicate of. Read as the superuser, whoever triggers it."""
        self.ensure_one()
        if not self.my2_email_unverified or not self.email_normalized:
            return self.browse()
        return (
            self.with_user(SUPERUSER_ID)
            .search(
                [
                    ("email_normalized", "=", self.email_normalized),
                    ("id", "!=", self.id),
                    ("my2_email_unverified", "=", False),
                    ("company_id", "in", [company.id, False]),
                ]
            )
            .with_env(self.env)
        )

    def _my2_email_has_login(self):
        """Whether someone already logs in with the email of this
        visitor-made partner, in any company: logins are shared by all
        companies, so no account could be created for this partner with
        it. Read as the superuser, whoever triggers it."""
        self.ensure_one()
        if not self.my2_email_unverified or not self.email_normalized:
            return False
        return bool(
            self.env["res.users"]
            .with_user(SUPERUSER_ID)
            .with_context(active_test=False)
            .search_count(
                [
                    ("login", "=ilike", escape_psql(self.email_normalized)),
                    ("partner_id", "!=", self.id),
                ],
                limit=1,
            )
        )

    def _my2_post_possible_duplicate(self, company):
        known = self._my2_known_donors(company)
        if not known and not self._my2_email_has_login():
            return
        websites = self.env["website"].search([("company_id", "=", company.id)])
        reviewer = websites.my2_duplicate_review_user_id[:1]
        website = websites.filtered(
            lambda w: w.my2_duplicate_review_user_id == reviewer
            if reviewer
            else w.is_my_compassion
        )[:1]
        partner = self.with_context(
            lang=reviewer.lang or website.default_lang_id.code or "en_US"
        )
        if known:
            note = Markup(
                partner.env._(
                    "A visitor sponsored with the email of %(partners)s. Nothing"
                    " proves it is the same person, so no account invitation was"
                    " sent. Check with them. If it is, move this contact's"
                    " sponsorship onto them, into their existing collection"
                    " group, then archive this contact. If it is not, send the"
                    " account invitation from this contact."
                )
            ) % {"partners": Markup(", ").join(p._get_html_link() for p in known)}
        else:
            # the account is a donor's of another company, whom the
            # staff of this one may not see: no link to them
            note = Markup(
                partner.env._(
                    "A visitor sponsored with an email that already logs in to"
                    " MyCompassion, possibly in another country. Nothing proves"
                    " it is the same person, and no second account can be"
                    " created with this email, so no account invitation was"
                    " sent. Check with the sponsor which email they want to"
                    " use."
                )
            )
        partner.message_post(body=note, subtype_xmlid="mail.mt_note")
        if reviewer:
            partner.activity_schedule(
                "mail.mail_activity_data_todo",
                summary=partner.env._("Possible duplicate contact"),
                note=note,
                user_id=reviewer.id,
            )
        self.my2_duplicate_flagged = True

    def write(self, vals):
        """A real name written over the placeholder another way than
        _my2_replace_placeholder_name (e.g. staff typing it on the partner
        after calling the donor) clears the flag too, and releases what
        waited for it, once the whole write is done (the name's inverse
        writes the first and last names one after the other)."""
        if (
            "my2_name_placeholder" in vals
            or not {"name", "firstname", "lastname"} & vals.keys()
            or self.env.context.get("my2_naming")
        ):
            return super().write(vals)
        placeholders = self.filtered("my2_name_placeholder")
        if not placeholders:
            return super().write(vals)
        res = super(Partner, self.with_context(my2_naming=True)).write(vals)
        named = placeholders.filtered(
            lambda p: (p.firstname or p.lastname)
            and self.MY2_PLACEHOLDER_NAME not in (p.firstname, p.lastname)
        )
        if named:
            named.write({"my2_name_placeholder": False})
            named._my2_on_placeholder_name_replaced()
        return res

    def _my2_cron_archive_abandoned_donors(self, limit=500):
        """Archive the donors of abandoned visitor checkouts: still the
        placeholder name after ABANDONED_DONOR_DAYS, no account, and nothing
        else - no contract, invoice or confirmed order, and no payment that
        went through or may still (_my2_used_donors). Each email
        step of a visitor creates one (an unverified email is never matched to
        an existing partner).

        Goes through all of them, limit at a time: the donors it keeps stay
        placeholders, and must not fill the batch of every later run."""
        domain = [
            ("my2_name_placeholder", "=", True),
            (
                "create_date",
                "<",
                fields.Datetime.now() - timedelta(days=ABANDONED_DONOR_DAYS),
            ),
            ("user_ids", "=", False),
        ]
        archived = 0
        last_id = 0
        while True:
            candidates = self.search(
                [*domain, ("id", ">", last_id)], order="id", limit=limit
            )
            if not candidates:
                break
            last_id = candidates[-1].id
            abandoned = candidates - candidates._my2_used_donors()
            abandoned.write({"active": False})
            archived += len(abandoned)
        _logger.info("Archived %s abandoned visitor donors.", archived)

    def _my2_used_donors(self):
        """The partners among self with a contract, an invoice, a confirmed
        order, or a payment that went through or may still
        (payment.transaction._my2_may_still_succeed)."""
        used = self.browse()
        for model, fnames, extra in (
            ("recurring.contract", ("partner_id", "correspondent_id"), []),
            ("account.move", ("partner_id",), []),
            ("sale.order", ("partner_id",), [("state", "=", "sale")]),
        ):
            records = self.env[model].with_context(active_test=False)
            for fname in fnames:
                used |= records.search([(fname, "in", self.ids), *extra]).mapped(fname)
        payments = self.env["payment.transaction"].search(
            [("partner_id", "in", self.ids)]
        )
        return used | payments._my2_may_still_succeed().partner_id

    def _my2_on_placeholder_name_replaced(self):
        """Everything that had to wait for the sponsor's real name.

        Extension point for the flows that complete a fast checkout. Kept
        best-effort: it runs inside payment notification handling, where an
        exception would roll back the recorded payment outcome and make the
        provider redeliver the notification into the same crash.

        Runs as the superuser, not as the user whose request gave the name
        (the public user for the thank-you and details forms): what it
        creates and queues - invitations, letters - is created, rendered and
        sent as the user of its environment.
        """
        if not self:
            return
        self = self.with_user(SUPERUSER_ID)
        try:
            with self.env.cr.savepoint():
                contracts = self.env["recurring.contract"].search(
                    [("partner_id", "in", self.ids)]
                )
                pending = contracts._my2_pending_portal_invitations()
                pending._my2_on_signup_confirmed()
        except Exception:
            _logger.error(
                "Could not run the post-placeholder handling of partners %s;"
                " their portal invitation may need to be sent by hand.",
                self.ids,
                exc_info=True,
            )
        try:
            with self.env.cr.savepoint():
                self.env["partner.communication.job"].search(
                    [
                        ("partner_id", "in", self.ids),
                        ("state", "=", "pending"),
                        ("config_id.my2_wait_for_name", "=", True),
                    ]
                )._my2_release_held()
        except Exception:
            _logger.error(
                "Could not release the communications held for the name of"
                " partners %s; they wait in the pending communications.",
                self.ids,
                exc_info=True,
            )

    def get_base_url(self):
        # Sponsors and donors get MyCompassion links (signup, password reset).
        self.ensure_one()
        if not self.user_ids or any(self.mapped("user_ids.share")):
            external_url = (
                self.env["ir.config_parameter"].sudo().get_param("web.external.url")
            )
            if external_url:
                return external_url
        return super().get_base_url()

    def get_portal_sponsorships(self, states=None):
        """Portal sponsorships, with grace handling for child departures.

        A terminated sponsorship whose exit communication has not been sent yet
        (``exit_communication_pending``) is still treated as active: it is
        returned when "active" is requested and withheld from "terminated", so
        the sponsor keeps seeing it until they are informed of the departure.
        """
        sponsorships = super().get_portal_sponsorships()
        if states is None:
            return sponsorships
        if not isinstance(states, list):
            states = [states]

        # only sponsorships which have the specified states
        result = sponsorships.filtered(lambda s: s.state in states)
        # sponsorships which have an exit communication pending
        pending_departures = sponsorships.filtered("exit_communication_pending")

        # add or remove the pending sponsorships based on the requested states
        if "active" in states:
            result |= pending_departures
        if "terminated" in states:
            result -= pending_departures
        return result

    def _compute_user_login(self):
        for partner in self:
            login = partner.mapped("user_ids.login")
            if len(login) > 0:
                partner.user_login = login[0]
            else:
                partner.user_login = False

    def _inverse_user_login(self):
        for partner in self:
            users = partner.user_ids
            if len(users) > 0:
                user = users[0]
                user.login = partner.user_login

    def has_unread_correspondence(self):
        """
        Check if the partner has at least one unread correspondence.
        """

        writable_child_ids = self.sponsorship_ids.child_id.filtered(
            "can_i_write_letter"
        ).ids
        correspondence = (
            self.env["correspondence"]
            .with_user(self.user_id)
            .search(
                [
                    ("partner_id", "=", self.id),
                    ("email_read", "=", False),
                    ("child_id", "in", writable_child_ids),
                    ("direction", "=", "Beneficiary To Supporter"),
                ],
                limit=1,
            )
        )
        return bool(correspondence)

    def _compute_is_sponsor(self):
        all_contracts = self.env["recurring.contract"].search(
            [
                "|",
                ("partner_id", "in", self.ids),
                ("correspondent_id", "in", self.ids),
                ("child_id", "!=", False),
            ]
        )
        contracts_by_partner = {}
        for c in all_contracts:
            if c.partner_id:
                contracts_by_partner.setdefault(c.partner_id.id, []).append(c)
            if c.correspondent_id and c.correspondent_id != c.partner_id:
                contracts_by_partner.setdefault(c.correspondent_id.id, []).append(c)

        for partner in self:
            partner_contracts = contracts_by_partner.get(partner.id, [])
            partner.is_sponsor = any(
                c.state in ["waiting", "mandate", "active"]
                or (c.state == "terminated" and not c.exit_communication_sent)
                for c in partner_contracts
            )

    def _search_is_sponsor(self, operator, value):
        """Same rule as _compute_is_sponsor, evaluated on the contracts."""
        if operator not in ("=", "!=") or not isinstance(value, bool):
            raise UserError(
                _("Operation not supported on is_sponsor: %(op)s %(value)s")
                % {"op": operator, "value": value}
            )
        contracts = (
            self.env["recurring.contract"]
            .sudo()
            .search(
                [
                    ("child_id", "!=", False),
                    "|",
                    ("state", "in", ["waiting", "mandate", "active"]),
                    "&",
                    ("state", "=", "terminated"),
                    ("exit_communication_sent", "=", False),
                ]
            )
        )
        partner_ids = (contracts.partner_id | contracts.correspondent_id).ids
        is_positive = (operator == "=") == value
        return [("id", "in" if is_positive else "not in", partner_ids)]

    def _compute_is_ex_sponsor(self):
        """
        Compute whether the partner is an ex-sponsor.

        This method checks if the partner has been a sponsor in the past but is not
        currently sponsoring a child. It searches for all sponsorship contracts
        associated with the partner and determines if all of them are in a
        'terminated' state (excluding those cancelled).
        """
        for partner in self:
            sponsorships = self.env["recurring.contract"].search(
                [
                    "|",
                    ("partner_id", "=", partner.id),
                    ("correspondent_id", "=", partner.id),
                    ("child_id", "!=", False),
                ],
            )
            partner.is_ex_sponsor = any(
                s.state == "terminated" for s in sponsorships
            ) and all(
                s.state in ["draft", "terminated", "cancelled"] for s in sponsorships
            )

    def _compute_is_donor(self):
        donors_data = self.env["account.move.line"].read_group(
            domain=[
                ("partner_id", "in", self.ids),
                ("payment_state", "=", "paid"),
                ("move_id.move_type", "=", "out_invoice"),
            ],
            fields=["partner_id"],
            groupby=["partner_id"],
        )
        donor_ids = {data["partner_id"][0] for data in donors_data}
        for partner in self:
            partner.is_donor = partner.id in donor_ids

    def _compute_is_writer(self):
        """
        Compute whether the partner can write letters to sponsored children.

        Letters remain allowed while the project is suspended: they are held
        as an "Exception" and auto-resubmitted once it reactivates (see
        sbc_compassion correspondence.create_commkit()).
        """
        for partner in self:
            sponsorships = partner.sponsorship_ids
            sponsorships -= sponsorships._filter_wrongly_activated()
            partner.is_writer = bool(
                sponsorships.with_context(allow_during_suspension=True).filtered_domain(
                    [
                        ("can_write_letter_grace", "=", True),
                        "|",
                        ("partner_id.portal_sponsorships", "=", "all_info"),
                        ("correspondent_id", "=", partner.id),
                    ]
                )
            )
