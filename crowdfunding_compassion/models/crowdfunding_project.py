#    Copyright (C) 2020 Compassion CH
#    @author: Quentin Gigon
import base64
import urllib.parse as urlparse
from datetime import date, datetime

from babel.dates import format_timedelta

from odoo import _, api, fields, models
from odoo.exceptions import ValidationError
from odoo.http import request
from odoo.tools import file_open, ormcache
from odoo.tools.image import ImageProcess

from ..exceptions import InvalidDeadlineException


class CrowdfundingProject(models.Model):
    _name = "crowdfunding.project"
    _inherit = [
        "website.published.mixin",
        "website.seo.metadata",
        "mail.thread",
        "mail.activity.mixin",
        "website.multi.mixin",
    ]
    _inherits = {"utm.campaign": "campaign_id"}
    _description = "Crowd-funding project"

    website_id = fields.Many2one(
        "website",
        default=lambda s: s.env.ref("crowdfunding_compassion.crowdfunding_website").id,
    )
    description = fields.Text(
        "Project description",
        help="Aim of the project, why you want to create it, for which purpose and "
        "any useful information that the donors should know.",
        required=True,
        translate=True,
    )
    description_short = fields.Text(compute="_compute_description_short")
    type = fields.Selection(
        [("individual", "Individual"), ("collective", "Collective")],
        required=True,
        default="individual",
        index=True,
    )
    deadline = fields.Date(
        "Deadline of project",
        help="Indicate when your project should end.",
        required=True,
        index=True,
    )
    time_left = fields.Char(compute="_compute_time_left")
    cover_photo = fields.Image(
        "Cover Photo",
        help="Upload a cover photo that represents your project. Best size: 900x400px",
        required=False,
        max_width=1024,
        max_height=512,
    )
    cover_photo_url = fields.Char(compute="_compute_cover_photo_url", required=False)
    presentation_video = fields.Char(
        help="Paste any video link that showcase your project"
        " (e.g. https://vimeo.com/jlkj34ek5)"
    )
    presentation_video_embed = fields.Char(compute="_compute_presentation_video_embed")
    facebook_url = fields.Char("Facebook link")
    twitter_url = fields.Char("X link")
    instagram_url = fields.Char("Instagram link")
    personal_web_page_url = fields.Char("Personal web page")
    product_id = fields.Many2one(
        "product.product",
        "Supported fund",
        domain=[("activate_for_crowdfunding", "=", True)],
    )
    product_price = fields.Float(
        compute="_compute_product_price", store=True, readonly=False
    )
    product_number_goal = fields.Integer(
        "Product goal",
        compute="_compute_product_number_goal",
        inverse="_inverse_product_number_goal",
    )
    product_number_reached = fields.Integer(
        "Product reached", compute="_compute_product_number_reached"
    )
    amount_reached = fields.Integer(compute="_compute_product_number_reached")
    number_sponsorships_goal = fields.Integer(
        "Sponsorships goal",
        compute="_compute_number_sponsorships_goal",
        inverse="_inverse_sponsorships_goal",
    )
    number_sponsorships_reached = fields.Integer(
        "Sponsorships reached", compute="_compute_number_sponsorships_reached"
    )
    number_csp_goal = fields.Integer(
        "Mums&Baby sponsorships goal",
        compute="_compute_number_sponsorships_goal",
        inverse="_inverse_csp_goal",
    )
    number_csp_reached = fields.Integer(
        "Mums&Baby sponsorships reached", compute="_compute_number_sponsorships_reached"
    )
    product_crowdfunding_impact = fields.Char(compute="_compute_impact_text")
    color_sponsorship = fields.Char(compute="_compute_color_sponsorship")
    color_product = fields.Char(compute="_compute_color_product")
    color = fields.Integer(
        compute="_compute_color", inverse="_inverse_color", store=True
    )
    sponsorship_ids = fields.Many2many(
        "recurring.contract", string="Sponsorships", compute="_compute_sponsorships"
    )
    csp_sponsorship_ids = fields.Many2many(
        "recurring.contract", string="Sponsorships", compute="_compute_csp_sponsorships"
    )
    invoice_line_ids = fields.One2many(
        "account.move.line", compute="_compute_invoice_line_ids", string="Donations"
    )
    project_owner_id = fields.Many2one("res.partner", "Project owner", required=True)
    owner_participant_id = fields.Many2one(
        "crowdfunding.participant", compute="_compute_owner_participant_id"
    )
    owner_number_sponsorships_goal = fields.Integer()
    owner_number_csp_goal = fields.Integer()
    owner_product_number_goal = fields.Integer()
    participant_ids = fields.One2many(
        "crowdfunding.participant", "project_id", string="Participants", required=True
    )
    number_participants = fields.Integer(compute="_compute_number_participants")
    event_id = fields.Many2one("crm.event.compassion", "Event")
    campaign_id = fields.Many2one(
        "utm.campaign", "UTM Campaign", required=True, ondelete="cascade"
    )
    state = fields.Selection(
        [("draft", "Draft"), ("active", "Active"), ("done", "Done")],
        required=True,
        default="draft",
        readonly=True,
    )
    owner_lastname = fields.Char(string="Your lastname")
    owner_firstname = fields.Char(string="Your firstname")
    active = fields.Boolean(default=True)

    @api.constrains("deadline", "state")
    def _check_deadline(self):
        for project in self:
            if project.state != "done" and project.deadline < date.today():
                raise InvalidDeadlineException

    @api.constrains("type", "participant_ids")
    def _check_type(self):
        for project in self:
            if project.type == "individual" and len(project.participant_ids) > 1:
                raise ValidationError(
                    _("Individual project can only have one participant.")
                )

    @api.constrains("presentation_video")
    def _check_presentation_video(self):
        if self.presentation_video:
            parsed_url = urlparse.urlparse(self.presentation_video)
            domain = parsed_url.netloc.lower()

            if not (
                domain == "youtube.com"
                or domain.endswith(".youtube.com")
                or domain == "vimeo.com"
                or domain.endswith(".vimeo.com")
            ):
                raise ValidationError(
                    _(
                        "The video link must be from the 'www.youtube.com' "
                        "or 'vimeo.com' domain only."
                    )
                )

    @api.constrains("facebook_url")
    def _check_facebook_url(self):
        if self.facebook_url:
            parsed_url = urlparse.urlparse(self.facebook_url)
            domain = parsed_url.netloc.lower()

            if not (domain == "facebook.com" or domain.endswith(".facebook.com")):
                raise ValidationError(
                    _("The facebook link must be from the 'facebook.com' domain only.")
                )

    @api.constrains("twitter_url")
    def _check_twitter_url(self):
        if self.twitter_url:
            parsed_url = urlparse.urlparse(self.twitter_url)
            domain = parsed_url.netloc.lower()

            if not (domain == "x.com" or domain.endswith(".x.com")):
                raise ValidationError(
                    _("The X link must be from the 'x.com' domain only.")
                )

    @api.constrains("instagram_url")
    def _check_instagram_url(self):
        if self.instagram_url:
            parsed_url = urlparse.urlparse(self.instagram_url)
            domain = parsed_url.netloc.lower()

            if not (domain == "instagram.com" or domain.endswith(".instagram.com")):
                raise ValidationError(
                    _(
                        "The instagram link must be from the "
                        "'instagram.com' domain only."
                    )
                )

    def _deadline_passed(self):
        """True once the project's deadline is over: the page then shows the
        project as closed."""
        self.ensure_one()
        return bool(self.deadline) and self.deadline < fields.Date.today()

    @api.depends("name")
    def _compute_display_name(self):
        """
        `name` is delegated to utm.campaign (_inherits), which the public
        user has no read access to at all - and Odoo deliberately does not
        let _inherits bypass that (related_sudo=False on inherited fields).
        The project's title is meant to be public (it's rendered directly on
        its own page), and some core mechanisms - e.g. the SEO-friendly URL
        slug builder - read display_name before a controller ever gets a
        chance to sudo() the record, so compute it with sudo here instead.
        """
        for project in self:
            project.display_name = project.sudo().name

    def _compute_description_short(self):
        for project in self:
            if len(project.description) > 100:
                project.description_short = project.description[0:100] + "..."
            else:
                project.description_short = project.description

    @api.depends("is_published")
    def _compute_color(self):
        for project in self:
            if project.website_published:
                project.color = 10
            else:
                project.color = 1

    def _inverse_color(self):
        # Allow setting manually a color
        return True

    def _compute_color_sponsorship(self):
        for project in self:
            if project.number_sponsorships_goal != 0:
                tx_sponsorships = (
                    project.number_sponsorships_reached
                    / project.number_sponsorships_goal
                ) * 100
                if tx_sponsorships >= 75.0:
                    project.color_sponsorship = "badge badge-success"
                else:
                    if 50.0 <= tx_sponsorships < 75.0:
                        project.color_sponsorship = "badge badge-warning"
                    else:
                        project.color_sponsorship = "badge badge-danger"
            else:
                project.color_sponsorship = "badge badge-info"

    def _compute_color_product(self):
        for project in self:
            if project.product_number_goal != 0:
                tx_product = (
                    project.product_number_reached / project.product_number_goal
                ) * 100
                if tx_product >= 75.0:
                    project.color_product = "badge badge-success"
                else:
                    if 50.0 <= tx_product < 75.0:
                        project.color_product = "badge badge-warning"
                    else:
                        project.color_product = "badge badge-danger"
            else:
                project.color_product = "badge badge-info"

    def _compute_number_participants(self):
        for project in self:
            project.number_participants = len(project.participant_ids)

    def _compute_impact_text(self):
        for project in self:
            product = project.product_id
            project.product_crowdfunding_impact = (
                product.crowdfunding_impact_text_passive_singular
                if product.impact_type == "large"
                else product.crowdfunding_impact_text_passive_plural
            )

    @api.depends("product_id")
    def _compute_product_price(self):
        for project in self:
            project.product_price = project.product_id.standard_price or 1

    @api.model_create_multi
    def create(self, vals_list):
        res = super().create(vals_list)
        for project in res:
            event = self.env["crm.event.compassion"].create(
                {
                    "name": project.name,
                    "type": "crowdfunding",
                    "crowdfunding_project_id": project.id,
                    "company_id": self.env.user.company_id.id,
                    "start_date": project.deadline,
                    "end_date": project.deadline,
                    "hold_start_date": date.today(),
                    "number_allocate_children": project.product_number_goal,
                    "planned_sponsorships": project.number_sponsorships_goal,
                    "ambassador_config_id": self.env.ref(
                        "crowdfunding_compassion.config_donation_received"
                    ).id,
                }
            )
            project.event_id = event
            self.env["recurring.contract.origin"].create(
                {
                    "type": "crowdfunding",
                    "event_id": event.id,
                    "analytic_id": event.analytic_id.id,
                }
            )
            project.add_owner2participants()
        return res

    def add_owner2participants(self):
        """Add the project owner to the participant list."""
        for project in self:
            if project.project_owner_id not in project.participant_ids.mapped(
                "partner_id"
            ):
                participant = {
                    "partner_id": project.project_owner_id.id,
                    "project_id": project.id,
                    "number_sponsorships_goal": project.owner_number_sponsorships_goal,
                    "number_csp_goal": project.owner_number_csp_goal,
                    "product_number_goal": project.owner_product_number_goal,
                }
                project.write({"participant_ids": [(0, 0, participant)]})

    # create an embedded version of the user input of presentation_video
    @api.onchange("presentation_video")
    def _compute_presentation_video_embed(self):
        if self.presentation_video:
            url_data = urlparse.urlparse(self.presentation_video)
            if "youtube" in url_data.hostname and "embed" not in url_data.path:
                query = urlparse.parse_qs(url_data.query)
                self.presentation_video_embed = "/".join(
                    [
                        url_data.scheme + "://" + url_data.hostname,
                        "embed",
                        query["v"][0],
                    ]
                )
            elif "vimeo" in url_data.hostname and "video" not in url_data.path:
                path_parts = url_data.path.split("/", 2)
                if len(path_parts) > 1:
                    self.presentation_video_embed = "/".join(
                        [
                            url_data.scheme + "://player." + url_data.hostname,
                            "video",
                            path_parts[1],
                        ]
                    )
                    if len(path_parts) > 2:
                        self.presentation_video_embed += "?h=" + path_parts[2]
                else:
                    self.presentation_video_embed = self.presentation_video
            else:
                self.presentation_video_embed = self.presentation_video
        else:
            self.presentation_video_embed = False

    def _compute_product_number_goal(self):
        for project in self:
            project.product_number_goal = sum(
                project.participant_ids.mapped("product_number_goal")
            )

    def _inverse_product_number_goal(self):
        for project in self:
            project._inverse_goal(
                "product_number_goal",
                project.product_number_goal,
                _("The product goal must be a positive number."),
            )

    def _compute_product_number_reached(self):
        # Compute with SQL query for good performance
        self.env.cr.execute(
            """
            SELECT p.id, SUM(il.price_total)
            FROM account_move_line il
            JOIN crowdfunding_participant pa ON pa.id = il.crowdfunding_participant_id
            JOIN crowdfunding_project p ON p.id = pa.project_id
            WHERE il.payment_state = 'paid'
            AND p.id = ANY(%s)
            GROUP BY p.id
        """,
            [self.ids],
        )
        results = {r[0]: r[1] for r in self.env.cr.fetchall()}
        for project in self:
            price_total = results.get(project.id, 0)
            project.amount_reached = round(price_total)
            project.product_number_reached = round(price_total / project.product_price)

    def _compute_number_sponsorships_goal(self):
        for project in self:
            project.number_sponsorships_goal = sum(
                project.participant_ids.mapped("number_sponsorships_goal")
            )
            project.number_csp_goal = sum(
                project.participant_ids.mapped("number_csp_goal")
            )

    def _inverse_goal(self, goal_field_name, new_goal, error_message):
        if new_goal < 0:
            raise ValidationError(error_message)
        previous_goal = sum(self.participant_ids.mapped(goal_field_name))
        if previous_goal == 0 and new_goal > 0:
            participants = self.participant_ids
            num_participants = len(participants)
            if num_participants > 0:
                base_goal = new_goal // num_participants
                remainder = new_goal % num_participants
                for participant in participants:
                    participant[goal_field_name] = base_goal
                # Add remainder to owner
                if remainder and self.owner_participant_id:
                    self.owner_participant_id[goal_field_name] += remainder
            return

        if new_goal == 0:
            for participant in self.participant_ids:
                participant[goal_field_name] = 0
        elif previous_goal != 0:
            for participant in self.participant_ids:
                proportion = participant[goal_field_name] / previous_goal
                participant[goal_field_name] = int(new_goal * proportion)

            updated_total_goal = sum(self.participant_ids.mapped(goal_field_name))
            total_diff = new_goal - updated_total_goal
            # Adjust the difference to the owner
            if total_diff != 0 and self.owner_participant_id:
                self.owner_participant_id[goal_field_name] += total_diff

    def _inverse_sponsorships_goal(self):
        for project in self:
            project._inverse_goal(
                "number_sponsorships_goal",
                project.number_sponsorships_goal,
                _("The sponsorships goal must be a positive number."),
            )

    def _inverse_csp_goal(self):
        for project in self:
            project._inverse_goal(
                "number_csp_goal",
                project.number_csp_goal,
                _("The Mums&Baby sponsorships goal must be a positive number."),
            )

    def _compute_sponsorships(self):
        for project in self:
            project.sponsorship_ids = self.env["recurring.contract"].search(
                [
                    ("campaign_id", "=", project.campaign_id.id),
                    ("type", "like", "S"),
                    ("type", "!=", "CSP"),
                    ("state", "!=", "cancelled"),
                ]
            )

    def _compute_csp_sponsorships(self):
        for project in self:
            project.csp_sponsorship_ids = self.env["recurring.contract"].search(
                [
                    ("campaign_id", "=", project.campaign_id.id),
                    ("type", "=", "CSP"),
                    ("state", "!=", "cancelled"),
                ]
            )

    def _compute_number_sponsorships_reached(self):
        for project in self:
            project.number_sponsorships_reached = len(project.sponsorship_ids)
            project.number_csp_reached = len(project.csp_sponsorship_ids)

    def _compute_website_url(self):
        for project in self:
            project.website_url = f"/project/{project.id}"

    def _compute_time_left(self):
        for project in self:
            project.time_left = format_timedelta(
                project.deadline - date.today(), locale=self.env.lang[:2]
            )

    def _compute_owner_participant_id(self):
        for project in self:
            project.owner_participant_id = project.participant_ids.filtered(
                lambda participant, _project=project: participant.partner_id
                == _project.project_owner_id
            ).id

    def _compute_cover_photo_url(self):
        domain = self.get_base_url()
        for project in self:
            project.cover_photo_url = (
                f"{domain}/web/content/crowdfunding.project/{project.id}/cover_photo"
            )

    def _compute_invoice_line_ids(self):
        for project in self:
            project.invoice_line_ids = self.env["account.move.line"].search(
                [("crowdfunding_participant_id", "in", project.participant_ids.ids)]
            )

    def validate(self):
        self.write({"state": "active", "is_published": True})
        comm_obj = self.env["partner.communication.job"]
        config = self.env.ref("crowdfunding_compassion.config_project_published")
        for project in self:
            # Send email to inform project owner
            comm_obj.create(
                {
                    "config_id": config.id,
                    "partner_id": project.project_owner_id.id,
                    "object_ids": project.id,
                }
            )

    def is_visible_to_website_visitor(self):
        """Same rules as the project page: the project must belong to the
        current website, and be published unless the visitor is a website
        designer. Uses the request user, as website forms are processed as
        superuser."""
        self.ensure_one()
        project = self.sudo()
        return project.can_access_from_current_website() and (
            project.website_published
            or request.env.user.has_group("website.group_website_designer")
        )

    @api.model
    def get_active_projects(
        self,
        limit=None,
        year=None,
        project_type=None,
        domain=None,
        offset=0,
        status="all",
    ):
        filters = list(
            filter(
                None,
                [
                    ("state", "!=", "draft"),
                    ("website_published", "=", True),
                    ("deadline", ">=", datetime(year, 1, 1)) if year else None,
                    ("create_date", "<=", datetime(year, 12, 31)) if year else None,
                    ("type", "=", project_type) if project_type else None,
                    ("deadline", ">=", date.today()) if status == "active" else None,
                    ("deadline", "<", date.today()) if status == "finish" else None,
                ],
            )
        )
        # only for active website
        if domain:
            filters += domain

        projects = self.search(
            filters, offset=offset, limit=limit, order="deadline DESC"
        )

        return projects

    def open_participants(self):
        return {
            "type": "ir.actions.act_window",
            "name": _("Participants"),
            "view_type": "form",
            "view_mode": "list,form" if self.type == "collective" else "form,list",
            "res_model": "crowdfunding.participant",
            "res_id": self.owner_participant_id.id,
            "domain": [("project_id", "=", self.id)],
            "target": "current",
            "context": self.env.context,
        }

    def open_donations(self):
        return {
            "type": "ir.actions.act_window",
            "name": _("Donations"),
            "view_type": "form",
            "view_mode": "list,form",
            "res_model": "account.move.line",
            "domain": [("crowdfunding_participant_id", "in", self.participant_ids.ids)],
            "target": "current",
            "context": {
                "default_tree_view": self.env.ref(
                    "crowdfunding_compassion.donation_tree_view"
                ).id,
                "search_default_paid": True,
            },
        }

    def open_sponsorships(self):
        return {
            "type": "ir.actions.act_window",
            "name": _("Participants"),
            "view_type": "form",
            "view_mode": "list,form",
            "res_model": "recurring.contract",
            "domain": [
                ("campaign_id", "=", self.campaign_id.id),
                ("type", "like", "S"),
            ],
            "target": "current",
        }

    def _default_website_meta(self):
        res = super()._default_website_meta()
        res["default_opengraph"]["og:description"] = res["default_twitter"][
            "twitter:description"
        ] = self.description
        res["default_opengraph"]["og:image"] = res["default_twitter"][
            "twitter:image"
        ] = self.cover_photo_url
        res["default_opengraph"]["og:image:secure_url"] = self.cover_photo_url
        res["default_opengraph"]["og:image:type"] = "image/jpeg"
        res["default_opengraph"]["og:image:width"] = "640"
        res["default_opengraph"]["og:image:height"] = "442"
        return res

    @ormcache()
    def get_sponsor_card_header_image(self):
        with file_open(
            "crowdfunding_compassion/static/src/img/sponsor_children_banner.jpg",
            "rb",
        ) as image_file:
            processed = (
                ImageProcess(image_file.read())
                .resize(max_width=400)
                .image_quality(75, "JPEG")
            )
        return base64.b64encode(processed or b"")

    @ormcache("value")
    def fund_impact_val_formatting(self, value):
        return format(value, ",d").replace(",", " ") if value > 9999 else value

    @ormcache()
    def _get_total_sponsorships_reached(self):
        return sum(self.sudo().search([]).mapped("number_sponsorships_reached"))

    def sponsorship_card_content(self):
        # Not cached as a whole: the translated strings depend on the language
        value = self._get_total_sponsorships_reached()
        return {
            "type": "sponsorship",
            "value": self.fund_impact_val_formatting(value),
            "name": _("Sponsor children"),
            "text": _("sponsored children") if value > 1 else _("sponsored child"),
            "description": _(
                """
For 42 francs a month, you're opening the way out of poverty for a child. Sponsorship
 ensures that the child is known, loved and protected. In particular, it gives the child
 access to schooling, tutoring, regular balanced meals, medical care and training in the
 spiritual field, hygiene, etc. Every week, the child participates in the activities of
 one of the project center of the 8,700 local churches that are partners of
 Compassion. They allow him or her to discover and develop his or her talents."""
            ),
            "icon_image": self.get_sponsor_icon(),
            "header_image": self.get_sponsor_card_header_image(),
        }

    @ormcache()
    def get_sponsor_icon(self):
        return base64.b64encode(
            file_open(
                "crowdfunding_compassion/static/src/img/icn_children.png", "rb"
            ).read()
        )

    def get_base_url(self):
        return self.env.ref("crowdfunding_compassion.crowdfunding_website").domain
