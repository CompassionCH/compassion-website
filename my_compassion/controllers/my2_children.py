##############################################################################
#
#    Copyright (C) 2025 Compassion CH (http://www.compassion.ch)
#    @author: Noé Berdoz <nberdoz@compassion.ch>
#
#    The licence is in the file __manifest__.py
#
##############################################################################
import json

import babel.dates

from odoo import _, http
from odoo.exceptions import AccessError
from odoo.http import request

from .my2_sponsorships import _get_reservation_uuid
from .website_utils import safe_int


class MyCompassionChildrenController(http.Controller):
    def _get_formatted_birthday(self, child):
        """
        Formats the child's full birthdate based on the current language context.
        Handles specific rules for EN (US/UK), FR, IT, DE and nordic languages.
        """
        if not child.birthdate:
            return ""

        lang_code = request.env.lang
        birthdate = child.birthdate
        day = birthdate.day
        year = birthdate.year

        # Get localized month name
        month = babel.dates.format_date(birthdate, format="MMMM", locale=lang_code)

        lang_prefix = lang_code[:2]

        # German, Norwegian, Danish, Finnish: Dot after day (e.g., 24. Januar)
        # Note: Swedish is excluded here as it typically uses a space (24 januari)
        if lang_prefix in {"de", "no", "nb", "nn", "da", "fi"}:
            return f"{day}. {month} {year}"

        # Swedish, French, Italian: Space after day (e.g., 24 januari)
        elif lang_prefix in {"fr", "it", "sv"}:
            # French specific: 1st is "1er"
            if lang_prefix == "fr" and day == 1:
                return f"1er {month} {year}"
            return f"{day} {month} {year}"

        # English Logic
        elif lang_prefix == "en":
            # Suffix calculation
            # Special cases for 11, 12, 13.
            if 11 <= day <= 13:
                suffix = "th"
            else:
                suffix = {1: "st", 2: "nd", 3: "rd"}.get(day % 10, "th")

            # US Format: Month Day+Suffix
            if lang_code == "en_US":
                return f"{month} {day}{suffix}, {year}"

            # UK/Other English: Day+Suffix Month
            return f"{day}{suffix} {month} {year}"

        # Fallback for other languages (Standard Day Month)
        else:
            return f"{day} {month} {year}"

    def _check_sponsored_child_access(self, child):
        """
        Private helper to securely fetch a sponsored child.
        Ensures the current user is a sponsor of the requested child.
        :param child: The requested child record to fetch.
        :raises: odoo.exceptions.AccessError if the user is not an active sponsor.
        """
        if child.state == "N":
            reservation_uuid = _get_reservation_uuid()
            if (
                not child.website_published
                or not child.is_available_for_web_sponsorship(reservation_uuid)
            ):
                raise AccessError(_("This child is not available for sponsorship."))
        if child.state == "P":
            if (
                not request.env.user.partner_id.sponsorship_ids.mapped("child_id")
                & child
            ):
                raise AccessError(
                    _("You are not authorized to view this child's information.")
                )

    def _get_authorized_partner_ids(self, child):
        """
        Get the list of partner IDs authorized to view timeline records.
        Includes the current partner and potentially the correspondent
        if portal settings allow.
        """
        partner = request.env.user.partner_id
        sponsorship = child.my_sponsorship_id

        # Include correspondent if user has full info access and isn't the correspondent
        if (
            partner != sponsorship.correspondent_id
            and partner.portal_sponsorships == "all_info"
        ):
            partner += sponsorship.correspondent_id

        return partner.ids

    def _get_timeline_count(self, child_id, partner_ids):
        """Get total count of timeline records (correspondence + gifts + child_pictures + start + end)."""
        # correspondence.child_id, sponsorship_gift.child_id and
        # sponsorship_gift.partner_id are related fields with no database
        # column of their own, so the child and the sponsor are read from the
        # sponsorship instead. See _get_timeline_data.
        sql = """
            SELECT
                (SELECT COUNT(*) FROM correspondence c
                 JOIN recurring_contract cs ON cs.id = c.sponsorship_id
                 WHERE cs.child_id = %(child_id)s AND c.partner_id = ANY(%(partner_ids)s) AND c.is_published = true)
                +
                (SELECT COUNT(*) FROM sponsorship_gift s
                 JOIN recurring_contract ss ON ss.id = s.sponsorship_id
                 WHERE ss.child_id = %(child_id)s AND ss.correspondent_id = ANY(%(partner_ids)s))
                +
                (SELECT COUNT(*)
                 FROM compassion_child_pictures p
                 JOIN recurring_contract rc ON rc.child_id = p.child_id
                 WHERE p.child_id = %(child_id)s
                 AND rc.partner_id = ANY(%(partner_ids)s)
                 AND rc.start_date <= p.create_date
                )
                +
                (SELECT SUM(
                        CASE WHEN rc.start_date IS NOT NULL THEN 1 ELSE 0 END
                            +
                        CASE WHEN rc.state = 'terminated' AND rc.end_date IS NOT NULL AND (rc.exit_communication_sent IS NOT NULL OR rc.end_reason_id NOT IN (SELECT res_id FROM ir_model_data WHERE module = 'sponsorship_compassion' AND name IN ('end_reason_depart', 'end_reason_mistake', 'end_reason_subreject'))) THEN 1 ELSE 0 END
                        ) as count
                FROM recurring_contract rc
                WHERE rc.child_id = %(child_id)s
                AND rc.partner_id = ANY(%(partner_ids)s))
                AS total
        """
        request.env.cr.execute(
            sql,
            {
                "child_id": child_id,
                "partner_ids": partner_ids,
            },
        )
        return request.env.cr.fetchone()[0] or 0

    def _get_sponsorship_start(self, child_id, partner_ids):
        """Earliest sponsorship start date for this child among the authorized
        partners' contracts, or None if there is no started contract."""
        contract = (
            request.env["recurring.contract"]
            .sudo()
            .search(
                [
                    ("child_id", "=", child_id),
                    ("partner_id", "in", partner_ids),
                    ("start_date", "!=", False),
                ],
                order="start_date asc",
                limit=1,
            )
        )
        return contract.start_date if contract else None

    def _get_beginning_picture_id(self, child_id, sponsorship_start):
        """The 'beginning of sponsorship' picture: the most recent child picture
        taken before the sponsorship start."""
        if not sponsorship_start:
            return None
        picture = (
            request.env["compassion.child.pictures"]
            .sudo()
            .search(
                [("child_id", "=", child_id), ("date", "<", sponsorship_start)],
                order="date desc, id desc",
                limit=1,
            )
        )
        return picture.id if picture else None

    def _get_timeline_data(
        self,
        child_id,
        partner_ids,
        offset,
        limit,
        sponsorship_start,
        beginning_picture_id,
    ):
        """Fetch paginated timeline records (correspondence + gifts) ordered by date."""
        # Several fields of correspondence and sponsorship_gift are related
        # fields: child_id, partner_id, gift_type and sponsorship_gift_type
        # have no database column that Odoo keeps up to date, only a leftover
        # column with old values in it. The query joins the sponsorship and the
        # gift type to read the live values.
        # ruff: noqa: E501 (query is more readable this way)
        sql = """
            SELECT *, COUNT(*) OVER () AS total_count FROM (
                SELECT
                    'correspondence' AS model,
                    c.uuid::text AS record_id,
                    '' AS amount,
                    '' AS currency_name,
                    c.direction AS metadata,
                    c.status_date AS event_date,
                    CASE
                        WHEN c.state = 'Published to Global Partner'
                            THEN %(title_corr_wrote)s
                        WHEN c.state = 'Printed and sent to ICP'
                            THEN %(title_corr_received)s
                        WHEN c.state IN ('Field Office translation queue', 'Global Partner translation queue')
                            THEN %(title_corr_translating)s
                        ELSE %(title_corr_processing)s
                    END AS title,
                    cs.child_id AS child_id
                FROM correspondence c
                JOIN recurring_contract cs ON cs.id = c.sponsorship_id
                WHERE cs.child_id = %(child_id)s
                  AND c.partner_id = ANY(%(partner_ids)s)
                  AND c.is_published = true

                UNION ALL

                SELECT
                    'sponsorship_gift' AS model,
                    s.id::text AS record_id,
                    s.amount::text AS amount,
                    COALESCE(rc.name, %(default_currency)s) AS currency_name,
                    COALESCE(gt.gmc_gift_type, '') || '|' || COALESCE(gt.gmc_sponsorship_gift_type, '') AS metadata,
                    s.create_date AS event_date,
                    CASE
                        WHEN gt.gmc_sponsorship_gift_type = 'Birthday' THEN %(title_gift_bday)s
                        WHEN gt.gmc_sponsorship_gift_type = 'General' THEN %(title_gift_general)s
                        WHEN gt.gmc_sponsorship_gift_type = 'Graduation/Final' THEN %(title_gift_grad)s
                        WHEN gt.gmc_gift_type = 'Family Gift' THEN %(title_gift_family)s
                        ELSE %(title_gift_default)s
                    END AS title,
                    ss.child_id AS child_id
                FROM sponsorship_gift s
                JOIN recurring_contract ss ON ss.id = s.sponsorship_id
                LEFT JOIN sponsorship_gift_type gt ON gt.id = s.gift_type_id
                LEFT JOIN account_move_line aml ON aml.gift_id = s.id
                LEFT JOIN res_currency rc ON rc.id = aml.currency_id
                WHERE ss.child_id = %(child_id)s
                  AND ss.correspondent_id = ANY(%(partner_ids)s)

                UNION ALL

                SELECT 'child_picture' AS model,
                    p.id::text AS record_id,
                    '' AS amount,
                    '' AS currency_name,
                    COALESCE(p.gender, '') AS metadata,
                    -- Show photos at their real date, or if older than
                    -- start of the sponsorship, then after the start (latest only)
                    GREATEST(p.date::timestamp, %(sponsorship_start)s::timestamp) AS event_date,
                    %(title_child_picture)s AS title,
                    p.child_id AS child_id
                FROM compassion_child_pictures p
                WHERE p.child_id = %(child_id)s
                AND (p.date >= %(sponsorship_start)s::timestamp OR p.id = %(beginning_picture_id)s::integer)

                UNION ALL

                SELECT
                    v.event_type  AS model,
                    rc.id::text AS record_id,
                    '' AS amount,
                    '' AS currency_name,
                    '' AS metadata,
                    v.event_date::timestamp AS event_date,
                    CASE v.event_type
                        WHEN 'start_sponsorship' THEN %(title_start_sponsorship)s
                        ELSE %(title_end_sponsorship)s
                    END AS title,
                    rc.child_id AS child_id
                  FROM recurring_contract rc
                  CROSS JOIN LATERAL (
                      VALUES
                          ('start_sponsorship', rc.start_date),
                          ('end_sponsorship', rc.end_date)
                      ) AS v(event_type, event_date)
                  WHERE rc.child_id = %(child_id)s
                  AND rc.partner_id = ANY(%(partner_ids)s)
                  AND v.event_date IS NOT NULL
                  AND (v.event_type = 'start_sponsorship' OR (rc.state = 'terminated' AND (rc.exit_communication_sent IS NOT NULL OR rc.end_reason_id NOT IN (SELECT res_id FROM ir_model_data WHERE module = 'sponsorship_compassion' AND name IN ('end_reason_depart', 'end_reason_mistake', 'end_reason_subreject')))))
            ) AS timeline
            ORDER BY event_date DESC,
                CASE WHEN model = 'start_sponsorship' THEN 0 ELSE 1 END DESC
            LIMIT %(limit)s OFFSET %(offset)s
        """
        params = {
            "child_id": child_id,
            "partner_ids": partner_ids,
            "sponsorship_start": sponsorship_start,
            "beginning_picture_id": beginning_picture_id,
            "default_currency": request.env.user.currency_id.name,
            "title_corr_wrote": _("Wrote you a letter"),
            "title_corr_received": _("Received your letter"),
            "title_corr_translating": _("Translating letter"),
            "title_corr_processing": _("Processing letter"),
            "title_gift_bday": _("Birthday gift"),
            "title_gift_general": _("General gift"),
            "title_gift_grad": _("Graduation/Final gift"),
            "title_gift_family": _("Family gift"),
            "title_gift_default": _("Received a gift"),
            "title_child_picture": _("New picture"),
            "title_start_sponsorship": _("Started sponsorship"),
            "title_end_sponsorship": _("Ended sponsorship"),
            "limit": limit,
            "offset": offset,
        }

        request.env.cr.execute(sql, params)
        return request.env.cr.dictfetchall()

    def _get_timeline_records(self, child_id, offset=0, limit=9):
        """
        Fetch timeline records (correspondence and gifts) for a child.

        :param child_id: ID of the child
        :param offset: Number of records to skip (for pagination)
        :param limit: Maximum number of records to return
        :return: Tuple of (records_list, total_count)
        """
        child = request.env["compassion.child"].browse(child_id)
        partner_ids = self._get_authorized_partner_ids(child)
        sponsorship_start = self._get_sponsorship_start(child_id, partner_ids)
        beginning_picture_id = self._get_beginning_picture_id(
            child_id, sponsorship_start
        )

        records = self._get_timeline_data(
            child_id,
            partner_ids,
            offset,
            limit,
            sponsorship_start,
            beginning_picture_id,
        )

        total = records[0]["total_count"] if records else 0

        return records, total

    @http.route("/my2/children", type="http", auth="user", website=True, sitemap=False)
    def my2_render_children_page(self, **kwargs):
        """
        Renders the children page related to the logged-in user's sponsorships.
        return: An HTTP response containing a rendered template with sponsorship data.
        """
        partner = request.env.user.partner_id

        # To keep a list of the latest correspondence with each sponsored child:
        latest_corr_by_child = {}
        correspondences_table = request.env["correspondence"].sudo()
        children_sponsored_by_partner = partner.sponsorship_ids.child_id
        domain = [
            "|",
            ("partner_id", "=", partner.id),
            (
                "child_id",
                "in",
                children_sponsored_by_partner.filtered("can_i_write_letter").ids,
            ),
            ("direction", "=", "Beneficiary To Supporter"),
            ("is_published", "=", True),
        ]

        received_correspondences = correspondences_table.search(
            domain,
            order="create_date desc",
        )

        for corr in received_correspondences:
            child_id = corr.child_id.id
            if child_id not in latest_corr_by_child:
                latest_corr_by_child[child_id] = corr

        breadcrumbs = [
            {"name": "Children", "url": "/my2/children/", "active": True},
        ]
        sponsorships = partner.sponsorship_ids.filtered("can_show_on_my_compassion")

        return request.render(
            "my_compassion.my2_children_page",
            {
                "active_sponsorships": sponsorships.filtered(
                    # all not terminated or terminated within grace period or exit comm not sent yet
                    lambda s: s.state != "terminated"
                    or s.can_write_letter_grace
                    or s.exit_communication_pending
                ),
                "ended_sponsorships": sponsorships.filtered(
                    # terminated and not within grace period, excluding specific end reasons and exit comm sent
                    lambda s: s.state == "terminated"
                    and not s.can_write_letter_grace
                    and not s.exit_communication_pending
                    and s.end_reason_id.name
                    not in ["Subreject", "Mistake from our staff"]
                ),
                "latest_correspondences_by_child_id": latest_corr_by_child,
                "breadcrumbs": breadcrumbs,
            },
        )

    @http.route(
        '/my2/children/<model("compassion.child"):child>',
        type="http",
        auth="public",
        website=True,
        sitemap=False,
    )
    def my2_render_child_timeline_page(self, child, **kwargs):
        """Renders the main timeline page with the initial batch of records."""
        try:
            self._check_sponsored_child_access(child)
        except AccessError:
            return request.redirect("/my2/children/")

        access_scope = "public" if child.is_published else "sponsor"

        records = []
        has_more_records = False

        if access_scope == "sponsor":
            offset = max(0, safe_int(kwargs.get("offset"), 0))
            limit = max(1, safe_int(kwargs.get("limit"), 9))

            records, total = self._get_timeline_records(child.id, offset, limit)
            has_more_records = total > offset + limit

        birthday_formatted = self._get_formatted_birthday(child)

        google_api_key = (
            request.env["ir.config_parameter"].sudo().get_param("google_maps_api_key")
        )
        google_custom_map_id = (
            request.env["ir.config_parameter"].sudo().get_param("google_custom_map_id")
        )

        # Generate the obfuscated if necessary
        obfuscated = child.project_id.gps_latitude_obfuscated
        if not obfuscated or int(obfuscated) == obfuscated:
            child.sudo().project_id._compute_gps_obfuscated()

        return request.render(
            "my_compassion.my2_child_timeline_page",
            {
                "compassion_child": child.sudo(),
                "records": records,
                "has_more_records": has_more_records,
                "access_scope": access_scope,
                "google_api_key": google_api_key,
                "google_custom_map_id": google_custom_map_id,
                "timezone": child.sudo().project_id.timezone,
                "birthday_formatted": birthday_formatted,
            },
        )

    @http.route(
        '/my2/children/<model("compassion.child"):child>/timeline-batch',
        type="json",
        auth="user",
        website=True,
        sitemap=False,
    )
    def my2_get_child_timeline_items(self, child, **kwargs):
        """API endpoint for infinite scroll. Returns a rendered HTML snippet."""
        try:
            self._check_sponsored_child_access(child)
        except AccessError:
            # For an API, it's better to return an empty or error response
            # than to redirect.
            return request.make_response("", headers={"Content-Type": "text/html"})

        offset = max(0, safe_int(kwargs.get("offset"), 0))
        limit = max(1, safe_int(kwargs.get("limit"), 9))

        records, total = self._get_timeline_records(child.id, offset, limit)
        has_more = total > offset + limit

        html = (
            request.env["ir.ui.view"]._render_template(
                "my_compassion.SponsorChildTimelineBatchComponent",
                {
                    "records": records,
                    "has_more_records": has_more,
                },
            )
            if records
            else ""
        )

        return {
            "html": html,
            "has_more_records": has_more,
        }

    @http.route(
        '/my2/children/<model("compassion.child"):child>/center-weather',
        type="http",
        auth="user",
        website=True,
    )
    def get_center_weather(self, child, **kw):
        """
        This controller returns the child's center weather as a JSON object.
        """

        try:
            self._check_sponsored_child_access(child)
        except AccessError:
            return request.make_response(
                json.dumps({"error": "Access Denied"}),
                headers=[("Content-Type", "application/json")],
                status=403,
            )
        project = child.sudo().project_id
        center_temperature = project.current_temperature_celsius
        weather_icon_id = project.weather_icon_id
        data = {
            "current_temperature": center_temperature,
            "weather_icon_id": weather_icon_id,
        }

        return request.make_response(
            json.dumps(data), headers=[("Content-Type", "application/json")]
        )
