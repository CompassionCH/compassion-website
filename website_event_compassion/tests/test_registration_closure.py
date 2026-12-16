from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import patch

from odoo import fields
from odoo.exceptions import UserError
from odoo.tests import TransactionCase, tagged

from odoo.addons.website.controllers.form import WebsiteForm

from ..controllers.website_form import EventRegistrationWebsiteForm


@tagged("post_install", "-at_install")
class TestRegistrationClosure(TransactionCase):
    """The website form refuses registrations once the event is closed,
    even when the page was opened before."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        now = fields.Datetime.now()
        cls.event = cls.env["event.event"].create(
            {
                "name": "T3687 closure",
                "date_begin": now + timedelta(days=60),
                "date_end": now + timedelta(days=67),
                "stage_id": cls.env.ref("event.event_stage_announced").id,
            }
        )
        cls.model = cls.env["ir.model"]._get("event.registration")
        cls.request = SimpleNamespace(env=cls.env)

    def _insert(self):
        with patch.object(WebsiteForm, "insert_record", return_value=1) as parent:
            EventRegistrationWebsiteForm().insert_record(
                self.request, self.model, {"event_id": self.event.id}, "", None
            )
        return parent.called

    def test_open_event_accepts_registration(self):
        self.event.registration_deadline = fields.Date.today()
        self.assertTrue(self._insert())

    def test_past_closure_date_refuses_registration(self):
        self.event.registration_deadline = fields.Date.today() - timedelta(days=1)
        with self.assertRaises(UserError):
            self._insert()

    def test_ended_event_refuses_registration(self):
        self.event.stage_id = self.env.ref("event.event_stage_done")
        with self.assertRaises(UserError):
            self._insert()

    def test_other_models_unchecked(self):
        self.event.registration_deadline = fields.Date.today() - timedelta(days=1)
        with patch.object(WebsiteForm, "insert_record", return_value=1) as parent:
            EventRegistrationWebsiteForm().insert_record(
                self.request,
                self.env["ir.model"]._get("crm.lead"),
                {"event_id": self.event.id},
                "",
                None,
            )
        self.assertTrue(parent.called)
