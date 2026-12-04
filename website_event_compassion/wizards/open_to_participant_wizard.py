##############################################################################
#
#    Copyright (C) 2018 Compassion CH (http://www.compassion.ch)
#    Releasing children from poverty in Jesus' name
#    @author: Emanuel Cino <ecino@compassion.ch>
#
#    The licence is in the file __manifest__.py
#
##############################################################################

from odoo import Command, _, fields, models


class OpenEventToParticipant(models.TransientModel):
    """This wizard generates a Gift Invoice for a given contract."""

    _name = "crm.event.compassion.open.wizard"
    _description = "Open event to participants wizard"

    registration_fee = fields.Float()
    product_id = fields.Many2one(
        "product.product",
        "Registration product",
        readonly=False,
    )
    seats_min = fields.Integer("Minimum participants required")
    seats_max = fields.Integer("Maximum participants allowed")
    fundraising = fields.Boolean()
    donation_product_id = fields.Many2one(
        "product.product", "Donation product", readonly=False
    )
    participants_amount_objective = fields.Integer(
        "Default raise objective by participant", default=10000
    )
    sponsorship_donation_value = fields.Float(
        "Sponsorship to CHF donation conversion",
        default=1000,
        help="This sets how much the barometer of the participant will be "
        "raised when a sponsorship is made for him.",
    )
    custom_amount_objective = fields.Boolean(
        "Participant can set his fundraising objective"
    )

    def open_event(self):
        event = self.env["crm.event.compassion"].browse(
            self.env.context.get("active_id")
        )
        event_vals = {
            "name": event.name,
            "event_type_id": event.event_type_id.id,
            "user_id": self.env.uid,
            "date_begin": event.start_date,
            "date_end": event.end_date,
            "compassion_event_id": event.id,
            "participants_amount_objective": self.participants_amount_objective,
            "custom_amount_objective": self.custom_amount_objective,
            "fundraising": self.fundraising,
            "donation_product_id": self.donation_product_id.id,
            "sponsorship_donation_value": self.sponsorship_donation_value,
            # Shown on the trip page (T3687)
            "seats_min": self.seats_min,
        }
        if self.seats_max:
            # Otherwise keep the limit defined on the registration template,
            # as an event limited to zero seat is always fully booked.
            event_vals["seats_max"] = self.seats_max
        odoo_event = self.env["event.event"].create(event_vals)
        ticket_vals = {
            "price": self.registration_fee,
            "product_id": self.product_id.id,
        }
        ticket = odoo_event.event_ticket_ids[:1]
        if ticket:
            ticket.write(ticket_vals)
        elif self.registration_fee:
            # The registration template may not define any ticket, in which
            # case the fee entered here would simply be lost.
            odoo_event.event_ticket_ids = [
                Command.create(
                    {
                        "name": _("Registration"),
                        "price": self.registration_fee,
                        "product_id": self.env.ref(
                            "event_product.product_product_event"
                        ).id,
                    }
                )
            ]
        event.odoo_event_id = odoo_event
        return {
            "name": "Event",
            "type": "ir.actions.act_window",
            "view_mode": "form",
            "res_model": "event.event",
            "res_id": odoo_event.id,
            "context": self.env.context,
            "target": "current",
        }
