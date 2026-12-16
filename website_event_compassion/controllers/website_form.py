from odoo import _
from odoo.exceptions import UserError

from odoo.addons.website.controllers.form import WebsiteForm


class EventRegistrationWebsiteForm(WebsiteForm):
    def insert_record(self, request, model, values, custom, meta=None):
        """Refuse a website registration once the event no longer takes them
        (closure date passed, event started or ended, full). The page hides
        the form then, but a page opened earlier can still be sent. Staff can
        still add registrations in the backend."""
        if model.sudo().model == "event.registration" and values.get("event_id"):
            event = request.env["event.event"].sudo().browse(values["event_id"])
            if event.exists() and (
                not event.registration_open or event.registration_full
            ):
                raise UserError(_("Registrations for this event are closed."))
        return super().insert_record(request, model, values, custom, meta=meta)
