from datetime import timedelta

from odoo import fields
from odoo.tests import TransactionCase, tagged


@tagged("post_install", "-at_install")
class TestEventPage(TransactionCase):
    """Values the trip page computes from what the Trip Planner sets in Odoo
    (T3687): the information list and the single room supplement."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        now = fields.Datetime.now()
        cls.odoo_event = cls.env["event.event"].create(
            {
                "name": "T3687 test trip",
                "date_begin": now + timedelta(days=30),
                "date_end": now + timedelta(days=37),
            }
        )
        cls.event = cls.env["crm.event.compassion"].create(
            {
                "name": "T3687 test trip",
                "type": "tour",
                "start_date": now + timedelta(days=30),
                "end_date": now + timedelta(days=37),
                "hold_start_date": now.date(),
                "user_id": cls.env.uid,
                "odoo_event_id": cls.odoo_event.id,
            }
        )
        cls.single_room = cls.env.ref(
            "website_event_compassion.product_template_single_room"
        ).product_variant_id
        cls.trip_price = cls.env.ref(
            "website_event_compassion.product_template_trip_price"
        ).product_variant_id

    def _add_ticket(self, product, price):
        return self.env["event.event.ticket"].create(
            {
                "name": product.name,
                "event_id": self.odoo_event.id,
                "product_id": product.id,
                "price": price,
            }
        )

    def test_side_info_lines_split_on_first_colon(self):
        self.event.website_side_info = (
            "<p>Travel costs: CHF 4300.– excl. flights</p>"
            "<p>Departure: 08:30 from Zurich</p>"
            "<p><br></p>"
            "<ul><li>Languages:German, French</li></ul>"
            "<p>Visa required<br>Fundraising goal : CHF 3000.–</p>"
        )
        self.assertEqual(
            self.event.get_side_info_lines(),
            [
                ("Travel costs", "CHF 4300.– excl. flights"),
                ("Departure", "08:30 from Zurich"),
                ("Languages", "German, French"),
                ("", "Visa required"),
                ("Fundraising goal", "CHF 3000.–"),
            ],
        )

    def test_side_info_lines_empty(self):
        for value in (False, "", "<p><br></p>"):
            self.event.website_side_info = value
            self.assertEqual(self.event.get_side_info_lines(), [])

    def test_single_room_price_from_ticket(self):
        self._add_ticket(self.trip_price, 4300)
        self._add_ticket(self.single_room, 200)
        currency = self.event.company_id.currency_id
        price = self.event.get_single_room_price()
        self.assertIn("200.–", price)
        self.assertIn(currency.symbol, price)
        self.assertNotIn("4300", price)

    def test_single_room_price_with_cents(self):
        self._add_ticket(self.single_room, 150.5)
        self.assertIn("150.50", self.event.get_single_room_price())

    def test_single_room_hidden_without_price(self):
        self.assertFalse(self.event.get_single_room_price())
        # A free single room ticket charges nothing: the option stays hidden.
        self._add_ticket(self.single_room, 0)
        self.assertFalse(self.event.get_single_room_price())

    def _labels(self):
        return [line[0] for line in self.event.get_info_lines()]

    def _value(self, label):
        return {line[0]: line[1] for line in self.event.get_info_lines()}[label]

    def test_info_lines_hidden_without_values(self):
        self.odoo_event.write({"seats_limited": False, "fundraising": False})
        self.assertEqual(self.event.get_info_lines(), [])

    def test_info_lines_number_of_participants(self):
        cases = [
            ({"seats_min": 10, "seats_limited": True, "seats_max": 30}, "10 to 30"),
            ({"seats_min": 0, "seats_limited": True, "seats_max": 30}, "Up to 30"),
            ({"seats_min": 10, "seats_limited": False}, "From 10"),
            ({"seats_min": 30, "seats_limited": True, "seats_max": 30}, "30"),
        ]
        for vals, expected in cases:
            self.odoo_event.write(vals)
            self.assertEqual(self._value("Number of participants"), expected, f"{vals}")

    def test_info_lines_from_setup(self):
        langs = (
            self.env["res.lang"]
            .with_context(active_test=False)
            .search([("code", "in", ["en_US", "fr_CH"])])
        )
        langs.active = True
        deposit = self.env.ref("event_product.product_product_event")
        self._add_ticket(self.trip_price, 1050)
        self.env["event.event.ticket"].create(
            {
                "name": "Registration",
                "event_id": self.odoo_event.id,
                "product_id": deposit.id,
                "price": 200,
            }
        )
        self.odoo_event.write(
            {
                "seats_limited": False,
                "website_language_ids": [(6, 0, langs.ids)],
                "registration_deadline": "2026-09-30",
                "fundraising": True,
                "participants_amount_objective": 3000,
            }
        )
        lines = self.event.with_context(lang="en_US").get_info_lines()
        self.assertEqual(
            [(label, value[-6:], note) for label, value, note in lines],
            [
                ("Languages", "nglish", ""),
                ("Registration closure", "9.2026", ""),
                ("Travel cost", "1250.–", ""),
                ("Fundraising goal", "3000.–", "per participant"),
                ("Deposit", "\xa0200.–", "non-refundable"),
            ],
        )
        # French is listed before English, whatever the selection order.
        self.assertEqual(lines[0][1], "French, English")
        self.assertEqual(lines[1][1], "30.09.2026")

    def test_fundraising_goal_only_with_fundraising(self):
        self.odoo_event.write(
            {"fundraising": False, "participants_amount_objective": 3000}
        )
        self.assertNotIn("Fundraising goal", self._labels())

    def test_registration_closes_after_deadline(self):
        self.odoo_event.stage_id = self.env.ref("event.event_stage_announced")
        today = fields.Date.context_today(self.odoo_event)
        self.odoo_event.registration_deadline = today
        self.assertTrue(self.odoo_event.registration_open)
        self.odoo_event.registration_deadline = today - timedelta(days=1)
        self.odoo_event.invalidate_recordset(["registration_open"])
        self.assertFalse(self.odoo_event.registration_open)
        self.assertTrue(self.odoo_event.registration_closed)

    def test_travel_cost_early_bird(self):
        deposit = self.env.ref("event_product.product_product_event")
        self.env["event.event.ticket"].create(
            {
                "name": "Registration",
                "event_id": self.odoo_event.id,
                "product_id": deposit.id,
                "price": 200,
            }
        )
        today = fields.Date.context_today(self.odoo_event)
        early_end = today + timedelta(days=10)
        tz_noon = fields.Datetime.to_datetime(early_end).replace(hour=10)
        early = self._add_ticket(self.trip_price, 950)
        early.end_sale_datetime = tz_noon
        later = self._add_ticket(self.trip_price, 1050)
        later.start_sale_datetime = tz_noon + timedelta(days=1)
        travel = {
            label: (value, note) for label, value, note in self.event.get_info_lines()
        }["Travel cost"]
        self.assertTrue(travel[0].endswith("\xa01150.–"))
        self.assertEqual(
            travel[1],
            f"until {early_end.strftime('%d.%m.%Y')}, then "
            + self.event._format_page_amount(1250),
        )
        # Once the early price is over, only the later price shows.
        early.end_sale_datetime = tz_noon - timedelta(days=20)
        later.start_sale_datetime = tz_noon - timedelta(days=19)
        travel = {
            label: (value, note) for label, value, note in self.event.get_info_lines()
        }["Travel cost"]
        self.assertTrue(travel[0].endswith("\xa01250.–"))
        self.assertEqual(travel[1], "")

    def test_open_registrations_keeps_minimum_participants(self):
        event = self.event.copy({"odoo_event_id": False, "name": "T3687 wizard trip"})
        wizard = (
            self.env["crm.event.compassion.open.wizard"]
            .with_context(active_id=event.id)
            .create(
                {
                    "seats_min": 6,
                    "seats_max": 20,
                    "product_id": self.env.ref(
                        "event_product.product_product_event"
                    ).id,
                }
            )
        )
        wizard.open_event()
        self.assertEqual(event.odoo_event_id.seats_min, 6)
        self.assertEqual(event.odoo_event_id.seats_max, 20)

    def test_non_trip_keeps_free_side_info(self):
        """Muskathlon pages show the calculated lines, and their side info
        stays free HTML (not split into lines)."""
        self.odoo_event.write({"seats_limited": True, "seats_max": 30})
        self.event.write(
            {"type": "sport", "website_side_info": "<p>Flights: Not included</p>"}
        )
        labels = [line[0] for line in self.event.get_page_info_lines()]
        self.assertIn("Number of participants", labels)
        self.assertNotIn("Flights", labels)
