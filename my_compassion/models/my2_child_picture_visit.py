##############################################################################
#
#    Copyright (C) 2026 Compassion CH (http://www.compassion.ch)
#    Releasing children from poverty in Jesus' name
#
#    The licence is in the file __manifest__.py
#
##############################################################################
from datetime import timedelta

from odoo import api, fields, models

# A picture is "new" for this many days after it arrived, unless the sponsor
# opened the child's Pictures page since.
NEW_PICTURE_DAYS = 90


class My2ChildPictureVisit(models.Model):
    """When a sponsor last opened the Pictures page of one child.

    Kept per sponsor and child rather than on the sponsorship: the payer and
    the correspondent of one sponsorship can both log in, and one of them
    opening the page must not hide the new pictures from the other.
    """

    _name = "my2.child.picture.visit"
    _description = "MyCompassion: last visit of a child's Pictures page"
    _rec_name = "child_id"

    partner_id = fields.Many2one(
        "res.partner", required=True, index=True, ondelete="cascade"
    )
    child_id = fields.Many2one("compassion.child", required=True, ondelete="cascade")
    last_visit = fields.Datetime(required=True)

    _sql_constraints = [
        (
            "partner_child_unique",
            "unique(partner_id, child_id)",
            "One visit date per sponsor and child.",
        )
    ]

    @api.model
    def _mark_visited(self, partner, child):
        """Record that the partner opened the child's Pictures page now."""
        now = fields.Datetime.now()
        visit = self.search(
            [("partner_id", "=", partner.id), ("child_id", "=", child.id)], limit=1
        )
        if visit:
            visit.last_visit = now
        else:
            self.create(
                {"partner_id": partner.id, "child_id": child.id, "last_visit": now}
            )

    @api.model
    def _get_new_since(self, partner, sponsorships):
        """Per child, the moment after which an arrived picture counts as new.

        That is the latest of: 90 days ago, the creation of the sponsorship
        (pictures already there are not news to the new sponsor), and the
        partner's last visit of the child's Pictures page. Ended sponsorships
        get no new pictures.

        :param sponsorships: recurring.contract of the partner
        :return: dict {child_id: datetime}
        """
        limit = fields.Datetime.now() - timedelta(days=NEW_PICTURE_DAYS)
        live = sponsorships.filtered(lambda s: s.child_id and s.state != "terminated")
        visits = self.search(
            [("partner_id", "=", partner.id), ("child_id", "in", live.child_id.ids)]
        )
        last_visit = {v.child_id.id: v.last_visit for v in visits}
        new_since = {}
        for sponsorship in live:
            child_id = sponsorship.child_id.id
            since = max(limit, sponsorship.create_date)
            if child_id in last_visit:
                since = max(since, last_visit[child_id])
            # Several contracts for one child: the earliest moment wins.
            new_since[child_id] = min(new_since.get(child_id, since), since)
        return new_since

    @api.model
    def _get_children_with_new_pictures(self, partner, sponsorships):
        """The children of these sponsorships that have a new picture, the one
        with the most recent new picture first."""
        new_since = self._get_new_since(partner, sponsorships)
        if not new_since:
            return self.env["compassion.child"]
        latest = {}
        pictures = self.env["compassion.child.pictures"].search_read(
            [
                ("child_id", "in", list(new_since)),
                ("create_date", ">", min(new_since.values())),
            ],
            ["child_id", "create_date"],
        )
        for picture in pictures:
            child_id = picture["child_id"][0]
            if picture["create_date"] > new_since[child_id]:
                latest[child_id] = max(
                    latest.get(child_id, picture["create_date"]),
                    picture["create_date"],
                )
        child_ids = sorted(latest, key=lambda c: latest[c], reverse=True)
        return self.env["compassion.child"].browse(child_ids)
