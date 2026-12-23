##############################################################################
#
#    Copyright (C) 2026 Compassion CH (http://www.compassion.ch)
#    Releasing children from poverty in Jesus' name
#
#    The licence is in the file __manifest__.py
#
##############################################################################
from datetime import datetime, timedelta

from odoo.tests import TransactionCase, tagged


@tagged("post_install", "-at_install")
class TestFundraiserSource(TransactionCase):
    """A fundraiser is the source of the sponsorships they bring."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        now = datetime.now()
        cls.compassion_event = cls.env["crm.event.compassion"].create(
            {
                "name": "Fundraiser source trip",
                "type": "tour",
                "start_date": now,
                "end_date": now + timedelta(days=1),
                "hold_start_date": now.date(),
                "user_id": cls.env.uid,
            }
        )
        cls.event = cls.env["event.event"].create(
            {
                "name": "Fundraiser source trip",
                "date_begin": now,
                "date_end": now + timedelta(days=1),
                "compassion_event_id": cls.compassion_event.id,
                "fundraising": True,
            }
        )
        cls.fundraiser = cls.env["res.partner"].create(
            {"name": "Fundraiser source runner"}
        )
        cls.sponsor = cls.env["res.partner"].create(
            {
                "name": "Fundraiser source sponsor",
                "country_id": cls.env.ref("base.ch").id,
            }
        )
        cls.registration = cls.env["event.registration"].create(
            {"event_id": cls.event.id, "partner_id": cls.fundraiser.id}
        )
        cls.group = cls.env["recurring.contract.group"].create(
            {
                "partner_id": cls.sponsor.id,
                "advance_billing_months": 1,
                "recurring_value": 1,
                "recurring_unit": "month",
            }
        )

    def _contract(self, **vals):
        return self.env["recurring.contract"].create(
            {
                "type": "O",
                "partner_id": self.sponsor.id,
                "group_id": self.group.id,
                "origin_id": self.compassion_event.origin_id.id,
                **vals,
            }
        )

    def test_trip_with_fundraising_is_a_campaign(self):
        campaign = self.compassion_event.campaign_id
        self.assertEqual(campaign.title, self.compassion_event.full_name)
        self.assertEqual(self.compassion_event.origin_id.campaign_id, campaign)
        self.assertTrue(self.compassion_event._is_peer_to_peer())

    def test_registration_gets_source(self):
        self.assertIn(self.fundraiser.name, self.registration.source_id.name)

    def test_no_source_without_fundraising(self):
        self.event.fundraising = False
        other = self.env["event.registration"].create(
            {"event_id": self.event.id, "partner_id": self.sponsor.id}
        )
        self.assertFalse(other.source_id)

    def test_sponsorship_takes_fundraiser_source(self):
        contract = self._contract(ambassador_id=self.fundraiser.id)
        self.assertEqual(contract.registration_id, self.registration)
        # The fundraiser replaces the source of the event
        self.assertEqual(contract.source_id, self.registration.source_id)
        self.assertNotEqual(contract.source_id, self.compassion_event.source_id)

    def test_sponsorship_keeps_own_source(self):
        own = self.env["utm.source"].create({"name": "Fundraiser source own"})
        contract = self._contract(ambassador_id=self.fundraiser.id, source_id=own.id)
        self.assertEqual(contract.source_id, own)

    def test_ambassador_set_later(self):
        contract = self._contract()
        self.assertEqual(contract.source_id, self.compassion_event.source_id)
        contract.ambassador_id = self.fundraiser
        self.assertEqual(contract.source_id, self.registration.source_id)

    def test_registered_to_two_website_events(self):
        """Two website events of one Compassion event: the registration not
        cancelled."""
        second_event = self.event.copy({"name": "Fundraiser source trip, part 2"})
        self.registration.action_cancel()
        second = self.env["event.registration"].create(
            {"event_id": second_event.id, "partner_id": self.fundraiser.id}
        )
        contract = self._contract(ambassador_id=self.fundraiser.id)
        self.assertEqual(contract.registration_id, second)
        self.assertEqual(contract.source_id, second.source_id)

    def test_no_registration_without_event(self):
        origin = self.env["recurring.contract.origin"].create(
            {"type": "partner", "partner_id": self.fundraiser.id}
        )
        contract = self._contract(ambassador_id=self.fundraiser.id, origin_id=origin.id)
        self.assertFalse(contract.registration_id)

    def test_ambassador_changed(self):
        other = self.env["res.partner"].create({"name": "Fundraiser source other"})
        other_registration = self.env["event.registration"].create(
            {"event_id": self.event.id, "partner_id": other.id}
        )
        contract = self._contract(ambassador_id=self.fundraiser.id)
        contract.ambassador_id = other
        self.assertEqual(contract.source_id, other_registration.source_id)
        # No fundraiser anymore: back to the source of the origin
        contract.ambassador_id = False
        self.assertNotEqual(contract.source_id, other_registration.source_id)
        self.assertTrue(contract._follows_origin("source_id"))

    def test_muskathlon_participants_are_fundraisers(self):
        """A Muskathlon (peer-to-peer) has fundraisers without the fundraising
        option, which is for trips."""
        now = datetime.now()
        muskathlon = self.env["crm.event.compassion"].create(
            {
                "name": "Fundraiser source Muskathlon",
                "type": "sport",
                "start_date": now,
                "end_date": now + timedelta(days=1),
                "hold_start_date": now.date(),
                "user_id": self.env.uid,
            }
        )
        event = self.env["event.event"].create(
            {
                "name": "Fundraiser source Muskathlon",
                "date_begin": now,
                "date_end": now + timedelta(days=1),
                "compassion_event_id": muskathlon.id,
            }
        )
        self.assertFalse(event.fundraising)
        registration = self.env["event.registration"].create(
            {"event_id": event.id, "partner_id": self.fundraiser.id}
        )
        self.assertTrue(registration.source_id)
        contract = self._contract(
            ambassador_id=self.fundraiser.id, origin_id=muskathlon.origin_id.id
        )
        self.assertEqual(contract.registration_id, registration)
        self.assertEqual(contract.source_id, registration.source_id)
        self.assertEqual(contract.campaign_id, muskathlon.campaign_id)
