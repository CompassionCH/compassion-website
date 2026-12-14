from odoo.tests import TransactionCase, tagged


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
        """The confirmation template resolves its language from the job's
        partner (partner.communication.job has no lang field)."""
        self.user.action_reset_password()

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
        self.assertEqual(job.email_template_id._render_lang(job.ids), {job.id: "fr_FR"})
