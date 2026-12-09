import base64
import io
import zipfile
from datetime import date, timedelta
from unittest.mock import patch

from werkzeug.exceptions import NotFound

from odoo import Command, fields
from odoo.tests import TransactionCase, tagged

from odoo.addons.website.tools import MockRequest

from ..controllers.my2_child_pictures import MyCompassionChildPicturesController
from ..controllers.my2_user import MyCompassionUserController

# A 1x1 PNG: enough for the download and zip code, which only copy the bytes.
PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNkYAAAAAYAAjCB0C8AAAAASUVORK5CYII="
)


@tagged("post_install", "-at_install")
class TestChildPictures(TransactionCase):
    """T3086: the Pictures page of a sponsored child, its downloads, and the
    "new picture" hint of the dashboard."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        # Creating a picture fetches it from the GMC media server: give it
        # local bytes instead.
        pictures_model = type(cls.env["compassion.child.pictures"])

        def fake_fetch(picture):
            picture.fullshot = base64.b64encode(PNG)
            return picture.date or fields.Date.today()

        cls.startClassPatcher(
            patch.object(pictures_model, "_fetch_and_attach_pictures", fake_fetch)
        )
        cls.startClassPatcher(
            patch.object(
                pictures_model,
                "_find_same_picture",
                lambda picture: picture.browse(),
            )
        )
        cls.controller = MyCompassionChildPicturesController()
        cls.project = cls.env["compassion.project"].create(
            {"fcp_id": "t3086_fcp", "last_update_date": fields.Date.today()}
        )
        cls.sponsor = cls.env["res.partner"].create(
            {
                "name": "Pictures Sponsor",
                "country_id": cls.env.ref("base.ch").id,
                "email": "t3086.sponsor@example.com",
            }
        )
        cls.user = (
            cls.env["res.users"]
            .with_context(no_reset_password=True)
            .create(
                {
                    "login": "t3086.sponsor@example.com",
                    "partner_id": cls.sponsor.id,
                    "groups_id": [Command.set([cls.env.ref("base.group_portal").id])],
                }
            )
        )
        cls.product = cls.env["product.product"].search(
            [("default_code", "=", "sponsorship")], limit=1
        )
        cls.group = cls.env["recurring.contract.group"].create(
            {"partner_id": cls.sponsor.id}
        )
        cls.amina = cls._create_child("Amina", "T3086A0001")
        cls.kofi = cls._create_child("Kofi", "T3086A0002")
        cls.stranger = cls._create_child("Stranger", "T3086A0003")
        cls.amina_sponsorship = cls._create_sponsorship(cls.amina)
        cls.kofi_sponsorship = cls._create_sponsorship(cls.kofi)
        # Sponsored by somebody else
        other = cls.env["res.partner"].create(
            {"name": "Other Sponsor", "country_id": cls.env.ref("base.ch").id}
        )
        cls._create_sponsorship(cls.stranger, other)

        cls.amina_old = cls._create_picture(cls.amina, date(2020, 5, 1), days_ago=400)
        cls.amina_new = cls._create_picture(cls.amina, date(2026, 1, 10), days_ago=5)
        cls.kofi_pic = cls._create_picture(cls.kofi, date(2024, 3, 1), days_ago=300)
        cls.stranger_pic = cls._create_picture(
            cls.stranger, date(2026, 1, 1), days_ago=5
        )

    @classmethod
    def _create_child(cls, name, local_id):
        return cls.env["compassion.child"].create(
            {
                "name": name,
                "preferred_name": name,
                "global_id": local_id.lower(),
                "local_id": local_id,
                "project_id": cls.project.id,
                "birthdate": date(2015, 1, 1),
            }
        )

    @classmethod
    def _create_sponsorship(cls, child, partner=None):
        partner = partner or cls.sponsor
        group = (
            cls.group
            if partner == cls.sponsor
            else cls.env["recurring.contract.group"].create({"partner_id": partner.id})
        )
        sponsorship = cls.env["recurring.contract"].create(
            {
                "child_id": child.id,
                "partner_id": partner.id,
                "correspondent_id": partner.id,
                "group_id": group.id,
                "pricelist_id": 1,
                # partner.sponsorship_ids only lists contracts with lines
                "contract_line_ids": [
                    Command.create({"product_id": cls.product.id, "amount": 50})
                ],
            }
        )
        # Set in SQL: the state transitions would talk to GMC.
        # The type too: creating a sponsorship ("S") would put a GMC hold on
        # the child.
        cls._sql_write(
            sponsorship, type="S", state="active", start_date=fields.Datetime.now()
        )
        # The sponsorship started long ago: its pictures are not news
        # because of the sponsorship start.
        cls._set_create_date(sponsorship, days_ago=1000)
        return sponsorship

    @classmethod
    def _create_picture(cls, child, picture_date, days_ago):
        picture = cls.env["compassion.child.pictures"].create(
            {
                "child_id": child.id,
                "image_url": f"https://media.ci.org/upload/x/{child.local_id}"
                f"_{picture_date}.jpg",
                "date": picture_date,
            }
        )
        picture.date = picture_date
        cls._set_create_date(picture, days_ago)
        return picture

    @classmethod
    def _sql_write(cls, record, **values):
        record.flush_recordset()
        assignments = ", ".join(f"{name} = %s" for name in values)
        cls.env.cr.execute(
            f"UPDATE {record._table} SET {assignments} WHERE id = %s",  # noqa: S608
            (*values.values(), record.id),
        )
        record.invalidate_recordset(list(values))
        cls.env.invalidate_all()

    @classmethod
    def _set_create_date(cls, record, days_ago):
        cls._sql_write(
            record, create_date=fields.Datetime.now() - timedelta(days=days_ago)
        )

    def _request(self, impersonated=False):
        mock = MockRequest(self.env(user=self.user))
        request = mock.__enter__()
        self.addCleanup(mock.__exit__, None, None, None)
        request.render = lambda template, values: values
        request.make_response = lambda data, headers: {
            "data": data,
            "headers": dict(headers),
        }
        if impersonated:
            request.session["impersonate_from_uid"] = self.env.ref("base.user_admin").id
        return request

    def _page(self, **kwargs):
        return self.controller.my2_render_child_pictures_page.original_endpoint(
            self.controller, **kwargs
        )

    def _download(self, **kwargs):
        return self.controller.my2_download_child_pictures.original_endpoint(
            self.controller, **kwargs
        )

    def _hint(self):
        controller = MyCompassionUserController()
        return controller._get_new_pictures_hint(self.user.partner_id)

    # Page and access

    def test_page_lists_the_child_pictures_newest_first(self):
        self._request()
        values = self._page(child_id=str(self.amina.id))
        self.assertEqual(
            [p["id"] for p in values["pictures"]],
            [self.amina_new.id, self.amina_old.id],
        )
        self.assertEqual(values["children"].mapped("preferred_name"), ["Amina", "Kofi"])
        self.assertEqual(values["pictures"][0]["age"], "11 years old")
        self.assertIn("/400x533", values["pictures"][0]["thumbnail_url"])
        self.assertEqual(values["texts"]["title"], "Pictures of Amina")
        self.assertEqual(values["texts"]["count"], "2 pictures")
        self.assertFalse(values["texts"]["ended"])

    def test_page_of_someone_elses_child_redirects(self):
        self._request()
        response = self._page(child_id=str(self.stranger.id))
        self.assertEqual(response.status_code, 303)

    def test_ended_sponsorship_shows_pictures_up_to_the_end(self):
        self._sql_write(
            self.amina_sponsorship,
            state="terminated",
            end_date=fields.Datetime.to_datetime("2025-01-01"),
        )
        self._request()
        values = self._page(child_id=str(self.amina.id))
        self.assertTrue(values["is_ended"])
        self.assertEqual([p["id"] for p in values["pictures"]], [self.amina_old.id])
        self.assertFalse(values["pictures"][0]["is_new"])
        self.assertIn("Your sponsorship ended on", values["texts"]["ended"])

    # Downloads

    def test_download_one_picture(self):
        self._request()
        response = self._download(
            child_id=str(self.amina.id), picture_id=str(self.amina_new.id)
        )
        self.assertEqual(response["data"], PNG)
        self.assertIn(
            "Amina_2026-01-10.png", response["headers"]["Content-Disposition"]
        )

    def test_download_all_is_a_zip_of_the_child_pictures(self):
        self._request()
        response = self._download(child_id=str(self.amina.id))
        with zipfile.ZipFile(io.BytesIO(response["data"])) as archive:
            self.assertEqual(
                sorted(archive.namelist()),
                ["Amina_2020-05-01.png", "Amina_2026-01-10.png"],
            )

    def test_download_of_someone_elses_picture_is_refused(self):
        self._request()
        with self.assertRaises(NotFound):
            self._download(child_id=str(self.stranger.id))
        with self.assertRaises(NotFound):
            # Own child, but a picture of another child
            self._download(
                child_id=str(self.amina.id), picture_id=str(self.stranger_pic.id)
            )

    # New pictures: badge and dashboard hint

    def test_new_picture_badge_and_hint_until_the_page_is_opened(self):
        self._request()
        hint = self._hint()
        self.assertEqual(hint["label"], "A new picture of Amina has arrived!")
        self.assertIn(f"child_id={self.amina.id}", hint["href"])

        values = self._page(child_id=str(self.amina.id))
        self.assertEqual(
            [p["is_new"] for p in values["pictures"]],
            [True, False],
            "only the picture that arrived 5 days ago is new",
        )
        self.assertFalse(self._hint(), "opening the page removes the hint")
        values = self._page(child_id=str(self.amina.id))
        self.assertFalse(values["pictures"][0]["is_new"])

    def test_staff_logged_in_as_the_sponsor_does_not_hide_the_hint(self):
        self._request(impersonated=True)
        self._page(child_id=str(self.amina.id))
        self.assertTrue(self._hint())

    def test_hint_for_several_children(self):
        self._set_create_date(self.kofi_pic, days_ago=2)
        self._request()
        hint = self._hint()
        self.assertEqual(hint["label"], "New pictures of your children have arrived!")
        # The child with the most recent new picture first
        self.assertIn(f"child_id={self.kofi.id}", hint["href"])

    def test_picture_older_than_90_days_or_the_sponsorship_is_not_new(self):
        self._set_create_date(self.amina_new, days_ago=91)
        self._request()
        self.assertFalse(self._hint())
        self._set_create_date(self.amina_new, days_ago=5)
        self._set_create_date(self.amina_sponsorship, days_ago=1)
        self.assertFalse(self._hint(), "pictures from before the sponsorship")

    # Templates

    def test_profile_button_renders_with_the_count(self):
        website = self.env.ref("my_compassion.my2_website")
        with MockRequest(self.env(user=self.user), website=website):
            button = str(
                self.env["ir.ui.view"]._render_template(
                    "my_compassion.my2_child_pictures_button",
                    {"compassion_child": self.amina, "pictures_count": 2},
                )
            )
        self.assertIn(f"/my2/children/pictures?child_id={self.amina.id}", button)
        self.assertIn(">2</span>", button)
