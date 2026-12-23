# The events with fundraisers (fundraising trips, Muskathlons) become
# campaigns and their participants sources; the sponsorships find the
# registration of their ambassador (never found before) and take the source
# of the fundraiser.
import logging

from odoo import SUPERUSER_ID, api

_logger = logging.getLogger(__name__)


def migrate(cr, version):
    if not version:
        return
    env = api.Environment(
        cr, SUPERUSER_ID, {"active_test": False, "tracking_disable": True}
    )
    events = env["event.event"].search(
        ["|", ("fundraising", "=", True), ("compassion_event_id", "!=", False)]
    )
    events = events.filtered(lambda e: e._has_fundraisers())
    events._fundraising_campaign()
    _logger.info(
        "%s events with fundraisers: campaigns and fundraiser sources", len(events)
    )

    contracts = env["recurring.contract"].search([("ambassador_id", "!=", False)])
    env.add_to_compute(contracts._fields["registration_id"], contracts)
    contracts.flush_recordset(["registration_id"])
    brought = contracts.filtered("registration_id")
    brought._source_from_registration()
    _logger.info(
        "%s sponsorships brought by a fundraiser: %s with the fundraiser source",
        len(brought),
        len(brought.filtered(lambda c: c.source_id == c.registration_id.source_id)),
    )
