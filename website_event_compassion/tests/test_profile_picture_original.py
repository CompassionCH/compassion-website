##############################################################################
#
#    Copyright (C) 2026 Compassion CH (http://www.compassion.ch)
#
#    The licence is in the file __manifest__.py
#
##############################################################################
import base64
from urllib.parse import unquote

from odoo.tests import HttpCase, new_test_user, tagged

from .common import RegistrationCase, download_link, picture, size


@tagged("post_install", "-at_install")
class TestProfilePictureOriginal(RegistrationCase):
    """The uploaded profile picture is kept as it is for the staff (T3630)."""

    def test_picture_kept_as_uploaded(self):
        registration = self.register(profile_picture=picture(4000, 3000))

        self.assertEqual(size(registration.profile_picture), (4000, 3000))

    def test_event_note_links_the_picture(self):
        registration = self.register(profile_picture=picture(4000, 3000))

        note = self.event.message_ids[:1]
        self.assertIn(f'data-oe-id="{registration.id}"', note.body)
        self.assertIn(download_link(registration, "T3630 participant"), note.body)

    def test_no_link_without_picture(self):
        registration = self.register()

        self.assertFalse(registration._get_profile_picture_download_url())
        self.assertNotIn("/web/content/", self.event.message_ids[:1].body)


@tagged("post_install", "-at_install")
class TestProfilePictureDownload(HttpCase, RegistrationCase):
    """The link of the staff notifications downloads the picture as uploaded,
    named after the participant, and only for logged-in users (T3630)."""

    def test_download_link(self):
        uploaded = picture(4000, 3000)
        registration = self.register(profile_picture=uploaded)
        link = registration._get_profile_picture_download_url()
        download = unquote(link.split("/web/login?redirect=", 1)[1])

        response = self.url_open(download)
        self.assertEqual(response.status_code, 404)

        new_test_user(self.env, login="t3630_staff", password="t3630_staff")
        self.authenticate("t3630_staff", "t3630_staff")
        response = self.url_open(download)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.content, base64.b64decode(uploaded))
        self.assertIn(
            "T3630 participant.jpg",
            unquote(response.headers["Content-Disposition"]),
        )
