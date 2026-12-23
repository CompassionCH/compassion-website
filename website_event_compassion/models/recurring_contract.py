##############################################################################
#
#    Copyright (C) 2018 Compassion CH (http://www.compassion.ch)
#    @author: Emanuel Cino <ecino@compassion.ch>
#    @author: Sebastien Toth <popod@me.com>
#
#    The licence is in the file __manifest__.py
#
##############################################################################

from odoo import api, fields, models


class RecurringContract(models.Model):
    _inherit = "recurring.contract"

    registration_id = fields.Many2one(
        "event.registration",
        compute="_compute_registration",
        store=True,
        readonly=False,
    )

    @api.depends("ambassador_id.registration_ids", "origin_id.event_id")
    def _compute_registration(self):
        for contract in self:
            event = contract.origin_id.event_id
            registrations = contract.ambassador_id.registration_ids.filtered(
                lambda r, e=event: e and r.compassion_event_id == e
            )
            # Registered to several website events of the Compassion event:
            # one that is not cancelled
            contract.registration_id = registrations.sorted(
                lambda r: r.state == "cancel"
            )[:1]

    @api.model_create_multi
    def create(self, vals_list):
        contracts = super().create(vals_list)
        contracts._source_from_registration()
        return contracts

    def write(self, vals):
        res = super().write(vals)
        if {"ambassador_id", "origin_id", "registration_id"} & set(vals):
            self._source_from_registration()
        return res

    def _source_from_registration(self):
        """A sponsorship brought by a fundraiser gets the source of the
        fundraiser, unless it has a source other than the one of its origin
        (or unknown) or of another fundraiser. Without fundraiser anymore, the
        source of a former fundraiser goes back to the one of the origin."""
        fundraiser_sources = (
            self.env["event.registration"]
            .with_context(active_test=False)
            .search([("source_id", "in", self.source_id.ids)])
            .source_id
        )
        for contract in self:
            source = contract.registration_id.source_id
            from_fundraiser = contract.source_id in fundraiser_sources
            if source == contract.source_id or not (
                from_fundraiser or contract._follows_origin("source_id")
            ):
                continue
            if source:
                contract.source_id = source
            elif from_fundraiser:
                contract._follow_origin("source_id")
