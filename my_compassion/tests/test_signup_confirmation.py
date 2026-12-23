import re
from unittest.mock import patch

from odoo.tests import HttpCase, TransactionCase, tagged

VERIFY_EMAIL = "odoo.addons.auth_signup_verify_email.controllers.main.validate_email"


@tagged("post_install", "-at_install")
class TestSignupConfirmation(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env["res.lang"]._activate_lang("fr_FR")
        cls.partner = cls.env["res.partner"].create(
            {
                "name": "Signup Confirmation Sponsor",
                "email": "signup.confirmation@example.com",
                "lang": "fr_FR",
            }
        )
        cls.user = (
            cls.env["res.users"]
            .with_context(no_reset_password=True)
            .create(
                {
                    "login": "signup.confirmation@example.com",
                    "partner_id": cls.partner.id,
                    "groups_id": [(6, 0, [cls.env.ref("base.group_portal").id])],
                }
            )
        )

    def test_confirmation_email_uses_partner_language(self):
        """A signup creates the confirmation job, and its template resolves the
        language from the job's partner (partner.communication.job has no lang
        field)."""
        # As the signup controller (auth_signup_verify_email) sends it. Without
        # create_user, a country module may send its own reset email instead.
        self.env["res.users"].with_context(create_user=True).reset_password(
            self.user.login
        )

        job = self.env["partner.communication.job"].search(
            [
                ("partner_id", "=", self.partner.id),
                (
                    "config_id",
                    "=",
                    self.env.ref("my_compassion.user_account_confirmation").id,
                ),
            ]
        )
        self.assertEqual(len(job), 1)
        self.assertEqual(job.state, "pending")
        self.assertTrue(job.body_html)
        self.assertEqual(job.email_template_id._render_lang(job.ids), {job.id: "fr_FR"})


@tagged("post_install", "-at_install")
class TestSignupLanguage(HttpCase):
    def test_account_is_in_the_language_of_the_page(self):
        """The account and its first email are in the language the person reads,
        not in the one of the website or of the template account."""
        french = self.env["res.lang"]._activate_lang("fr_FR")
        english = self.env.ref("base.lang_en")
        self.env.ref("base.template_portal_user_id").lang = "en_US"
        self.env.ref("my_compassion.my2_website").write(
            {
                "domain": self.base_url(),
                "auth_signup_uninvited": "b2c",
                "default_lang_id": english.id,
                "language_ids": [(6, 0, (english | french).ids)],
            }
        )
        signup_url = f"/{french.url_code}/web/signup"
        page = self.url_open(signup_url).text
        login = "signup.language@example.com"
        recaptcha = patch.object(
            self.registry["ir.http"], "_verify_request_recaptcha_token"
        )
        with patch(VERIFY_EMAIL), recaptcha:
            self.url_open(
                signup_url,
                data={
                    "csrf_token": re.search(
                        r'name="csrf_token"\s+value="([^"]+)"', page
                    ).group(1),
                    "login": login,
                    "name": "Signup Language",
                    "privacy_policy": "accepted",
                },
            )
        partner = self.env["res.users"].search([("login", "=", login)]).partner_id
        self.assertEqual(partner.lang, "fr_FR")
        job = self.env["partner.communication.job"].search(
            [
                ("partner_id", "=", partner.id),
                (
                    "config_id",
                    "=",
                    self.env.ref("my_compassion.user_account_confirmation").id,
                ),
            ]
        )
        self.assertEqual(len(job), 1)
        self.assertEqual(job.email_template_id._render_lang(job.ids), {job.id: "fr_FR"})
