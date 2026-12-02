from odoo import fields
from odoo.tests import TransactionCase, tagged


@tagged("post_install", "-at_install")
class TestGiftLimitsCurrency(TransactionCase):
    """A gift's limits on MyCompassion are the rule in the currency of the
    company when it has one, else the official rule (in USD) converted."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.usd = cls.env.ref("base.USD")
        cls.sek = cls.env.ref("base.SEK")
        cls.nok = cls.env.ref("base.NOK")
        (cls.usd | cls.sek | cls.nok).active = True
        cls.sweden = cls.env["res.company"].create(
            {"name": "Gift Limits SE", "currency_id": cls.sek.id}
        )
        cls.norway = cls.env["res.company"].create(
            {"name": "Gift Limits NO", "currency_id": cls.nok.id}
        )
        # explicit rates for the office: 1 USD = 10 NOK
        today = fields.Date.today()
        cls.env["res.currency.rate"].create(
            [
                {
                    "currency_id": cls.nok.id,
                    "company_id": cls.norway.id,
                    "name": today,
                    "rate": 1.0,
                },
                {
                    "currency_id": cls.usd.id,
                    "company_id": cls.norway.id,
                    "name": today,
                    "rate": 0.1,
                },
            ]
        )
        gift_type = cls.env["sponsorship.gift.type"].create(
            {"name": "Gift Limits Type", "code": "gift_limits_type"}
        )
        cls.gift = cls.env["product.template"].create(
            {
                "name": "Gift Limits Gift",
                "type": "service",
                "sponsorship_gift_type_id": gift_type.id,
            }
        )
        Threshold = cls.env["gift.threshold.settings"]
        Threshold.create(
            {
                "gift_type_id": gift_type.id,
                "currency_id": cls.usd.id,
                "min_amount": 10,
                "max_amount": 150,
                "gift_frequency": 2,
                "yearly_threshold": True,
            }
        )
        Threshold.create(
            {
                "gift_type_id": gift_type.id,
                "currency_id": cls.sek.id,
                "min_amount": 200,
                "max_amount": 1200,
                "gift_frequency": 1,
                "yearly_threshold": True,
            }
        )
        cls.partner = cls.env["res.partner"].create({"name": "Gift Limits Donor"})

    def test_company_with_its_own_rule(self):
        limits = self.gift.get_donation_limits(self.sweden, self.partner)
        self.assertEqual(
            limits,
            {"min_amount": 200, "max_amount": 1200, "remaining_donations": 1},
        )

    def test_company_without_its_own_rule_gets_the_official_one(self):
        limits = self.gift.get_donation_limits(self.norway, self.partner)
        self.assertEqual(
            limits,
            {"min_amount": 100, "max_amount": 1500, "remaining_donations": 2},
        )
