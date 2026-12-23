##############################################################################
#
#    Copyright (C) 2026 Compassion CH (http://www.compassion.ch)
#
#    The licence is in the file __manifest__.py
#
##############################################################################
import base64

from odoo import http
from odoo.tests import HttpCase, new_test_user, tagged

from .common import RegistrationCase


@tagged("post_install", "-at_install")
class TestReceiptPreference(HttpCase, RegistrationCase):
    """The forms of a participant are saved through the same model: only the
    profile form changes whether they receive the receipts of the donations."""

    @classmethod
    def setUpClass(cls):
        """Without reCAPTCHA key, the forms are accepted without outside call."""
        super().setUpClass()
        cls.env["ir.config_parameter"].sudo().set_param("recaptcha_private_key", False)
        new_test_user(
            cls.env,
            login="receipt_participant",
            password="receipt_participant",
            groups="base.group_portal",
            partner_id=cls.partner.id,
        )

    def setUp(self):
        super().setUp()
        self.registration = self.register()
        self.assertTrue(self.partner.receive_ambassador_receipts)
        self.authenticate("receipt_participant", "receipt_participant")

    def _submit(self, files=None, **data):
        response = self.url_open(
            "/website/form/event.registration.form",
            data={
                "registration_id": self.registration.id,
                "csrf_token": http.Request.csrf_token(self),
                **data,
            },
            files=files,
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json().get("id"), response.text)
        self.env.invalidate_all()

    def _upload(self, field_name):
        content = f"scan of the {field_name}".encode()
        self._submit(files={f"{field_name}[0][0]": ("scan.txt", content)})
        document = self.registration.with_context(bin_size=False)[field_name]
        self.assertEqual(base64.b64decode(document), content)

    def test_uploaded_document_keeps_receipts(self):
        for field_name in ("passport", "criminal_record"):
            with self.subTest(field_name):
                self.partner.receive_ambassador_receipts = True
                self._upload(field_name)
                self.assertTrue(self.partner.receive_ambassador_receipts)

    def test_uploaded_document_keeps_refusal_of_receipts(self):
        self.partner.receive_ambassador_receipts = False
        self._upload("passport")
        self.assertFalse(self.partner.receive_ambassador_receipts)

    def test_profile_with_unticked_box_stops_receipts(self):
        """The browser leaves an unticked box out of the form."""
        self._submit(profile_name="Runner", ambassador_quote="Go")
        self.assertEqual(self.registration.profile_name, "Runner")
        self.assertFalse(self.partner.receive_ambassador_receipts)

    def test_profile_with_ticked_box_gives_receipts(self):
        self.partner.receive_ambassador_receipts = False
        self._submit(
            profile_name="Runner",
            ambassador_quote="Go",
            receive_ambassador_receipts="on",
        )
        self.assertTrue(self.partner.receive_ambassador_receipts)
