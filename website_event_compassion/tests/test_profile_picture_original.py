##############################################################################
#
#    Copyright (C) 2026 Compassion CH (http://www.compassion.ch)
#
#    The licence is in the file __manifest__.py
#
##############################################################################
from odoo.tests import tagged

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
