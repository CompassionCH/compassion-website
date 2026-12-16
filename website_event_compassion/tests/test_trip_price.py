from datetime import date, datetime, timedelta

from odoo import fields
from odoo.tests import TransactionCase, tagged


@tagged("post_install", "-at_install")
class TestTripPrice(TransactionCase):
    """A trip can have several prices, each sold over a period: the price
    that applies is the one sold on the given date."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        now = fields.Datetime.now()
        cls.event = cls.env["event.event"].create(
            {
                "name": "T3687 trip prices",
                "date_begin": now + timedelta(days=60),
                "date_end": now + timedelta(days=67),
            }
        )
        cls.trip_price = cls.env.ref(
            "website_event_compassion.product_template_trip_price"
        ).product_variant_id

    def _add_ticket(self, price, start=None, end=None):
        return self.env["event.event.ticket"].create(
            {
                "name": f"Travel costs {price}",
                "event_id": self.event.id,
                "product_id": self.trip_price.id,
                "price": price,
                "start_sale_datetime": start,
                "end_sale_datetime": end,
            }
        )

    def test_single_price_applies_any_day(self):
        ticket = self._add_ticket(1000)
        self.assertEqual(self.event._get_trip_price_ticket(date(2020, 1, 1)), ticket)

    def test_early_and_late_price(self):
        early = self._add_ticket(950, end=datetime(2026, 12, 31, 22, 0))
        late = self._add_ticket(1050, start=datetime(2027, 1, 1, 0, 0))
        self.assertEqual(self.event._get_trip_price_ticket(date(2026, 12, 1)), early)
        self.assertEqual(self.event._get_trip_price_ticket(date(2027, 1, 5)), late)

    def test_no_trip_price(self):
        self.assertFalse(self.event._get_trip_price_ticket(date(2027, 1, 5)))

    def test_invoice_price_uses_event_local_date(self):
        """A registration just after local midnight (still the day before
        in UTC) gets the price of the local day."""
        self.event.date_tz = "Europe/Zurich"
        self._add_ticket(950, end=datetime(2026, 12, 31, 22, 0))
        late = self._add_ticket(1050, start=datetime(2026, 12, 31, 23, 0))
        # 01.01.2027 00:30 in Zurich
        registration = self.env["event.registration"].new(
            {"event_id": self.event.id, "create_date": datetime(2026, 12, 31, 23, 30)}
        )
        self.assertEqual(registration._get_trip_price_ticket(), late)
