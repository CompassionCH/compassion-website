from datetime import timedelta
from unittest.mock import patch

from odoo import fields
from odoo.tests import TransactionCase

from odoo.addons.website.tools import MockRequest

from ..controllers.my2_children import MyCompassionChildrenController
from .common import make_test_project


class TestChildTimeline(TransactionCase):
    """Timeline entries use the sponsorship and gift type as their source."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.controller = MyCompassionChildrenController()
        # The sponsorship takes its country from the sponsor, and it is required.
        cls.partner = cls.env["res.partner"].create(
            {
                "name": "Timeline Sponsor",
                "country_id": cls.env.ref("base.se").id,
            }
        )
        project = make_test_project(cls.env, "timeline_test_fcp")
        cls.child = cls.env["compassion.child"].create(
            {
                "name": "Timeline Child",
                "global_id": "timeline_test_child",
                # The sponsorship display name needs the child code.
                "local_id": "TL1234567",
                "project_id": project.id,
            }
        )
        group = cls.env["recurring.contract.group"].create(
            {"partner_id": cls.partner.id}
        )
        cls.start = fields.Date.today() - timedelta(days=10)
        cls.sponsorship = cls.env["recurring.contract"].create(
            {
                "child_id": cls.child.id,
                "partner_id": cls.partner.id,
                "correspondent_id": cls.partner.id,
                "group_id": group.id,
                "pricelist_id": 1,
                "start_date": cls.start,
            }
        )
        cls.after_date = cls.start + timedelta(days=3)
        dates = (cls.start - timedelta(days=2), cls.after_date)
        pixels = (
            b"R0lGODlhAQABAIAAAP///wAAACwAAAAAAQABAAACAkQBADs=",
            b"R0lGODlhAQABAIAAAAAAAP///ywAAAAAAQABAAACAkQBADs=",
        )

        def picture_date(picture, *args, **kwargs):
            return picture.date

        with patch.object(
            cls.registry["compassion.child.pictures"], "_get_picture", picture_date
        ):
            cls.before, cls.after = cls.env["compassion.child.pictures"].create(
                [
                    {
                        "child_id": cls.child.id,
                        "date": date,
                        "image_url": f"https://example.org/{date}.gif",
                        "fullshot": pixel,
                        "headshot": pixel,
                    }
                    for date, pixel in zip(dates, pixels, strict=True)
                ]
            )
        cls.gift = cls.env["sponsorship.gift"].create(
            {
                "sponsorship_id": cls.sponsorship.id,
                "gift_type_id": cls.env.ref(
                    "sponsorship_compassion.gift_type_birthday"
                ).id,
                "amount": 30.0,
            }
        )
        # is_published is computed. A letter from the sponsor is published as
        # soon as it is not in an error state, while a letter from the child
        # waits for its sponsor communication to be sent.
        cls.letter = cls.env["correspondence"].create(
            {
                "sponsorship_id": cls.sponsorship.id,
                "partner_id": cls.partner.id,
                "direction": "Supporter To Beneficiary",
                "status_date": fields.Datetime.now(),
            }
        )

    def _timeline(self, limit=20):
        with (
            MockRequest(self.env),
            patch.object(
                self.controller,
                "_get_authorized_partner_ids",
                return_value=self.partner.ids,
            ),
        ):
            return self.controller._get_timeline_records(self.child.id, limit=limit)

    def _count(self):
        with MockRequest(self.env):
            return self.controller._get_timeline_count(self.child.id, self.partner.ids)

    def test_gift_is_listed_with_its_type(self):
        records, _total = self._timeline()
        gifts = [r for r in records if r["model"] == "sponsorship_gift"]
        self.assertEqual(len(gifts), 1, "the sponsored child's gift must be listed")
        # The template branches on this string, so it must never be None.
        self.assertEqual(gifts[0]["metadata"], "Beneficiary Gift|Birthday")
        self.assertEqual(gifts[0]["title"], "Birthday gift")

    def test_letter_is_listed(self):
        self.assertTrue(self.letter.is_published, "fixture must be a published letter")
        # The sponsorship identifies the child even on letters with no stored child.
        self.letter.flush_recordset(["child_id"])
        self.env.cr.execute(
            "UPDATE correspondence SET child_id = NULL WHERE id = %s", [self.letter.id]
        )
        records, _total = self._timeline()
        letters = [r for r in records if r["model"] == "correspondence"]
        self.assertEqual(len(letters), 1, "the child's published letter must be listed")

    def test_count_matches_the_listed_records(self):
        records, total = self._timeline()
        self.assertEqual(total, 5)
        self.assertEqual(len(records), total)
        self.assertEqual(self._count(), total)
        page, page_total = self._timeline(limit=1)
        self.assertEqual(len(page), 1)
        self.assertEqual(page_total, total)

    def test_pictures_are_dated_from_the_sponsorship_start(self):
        records, _total = self._timeline()
        pictures = [
            (row["record_id"], row["event_date"].date())
            for row in records
            if row["model"] == "child_picture"
        ]
        self.assertEqual(
            pictures,
            [(str(self.after.id), self.after_date), (str(self.before.id), self.start)],
        )

    def test_batch_template_renders(self):
        records, _total = self._timeline()
        self.assertTrue(records)
        with MockRequest(self.env, website=self.env.ref("my_compassion.my2_website")):
            self.env["ir.ui.view"]._render_template(
                "my_compassion.SponsorChildTimelineBatchComponent",
                {"records": records},
            )
