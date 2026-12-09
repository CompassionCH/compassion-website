from odoo.tests.common import TransactionCase


class TestPortalSignupUrl(TransactionCase):
    def _signup_url(self, partner):
        registration = self.env["event.registration"].new({"partner_id": partner.id})
        return registration.portal_signup_url

    def test_partner_without_user_gets_a_signup_token(self):
        partner = self.env["res.partner"].create({"name": "Muskathlon Participant"})
        url = self._signup_url(partner)
        self.assertIn("/web/signup", url)
        self.assertIn("token=", url)
        self.assertIn("redirect=%2Fmy%2Fevents", url)

    def test_partner_with_user_gets_a_login_url(self):
        user = self.env["res.users"].create(
            {"name": "Muskathlon User", "login": "muskathlon.user@example.com"}
        )
        url = self._signup_url(user.partner_id)
        self.assertIn("/web/login", url)
        self.assertNotIn("token=", url)
