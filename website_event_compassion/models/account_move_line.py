##############################################################################
#
#    Copyright (C) 2026 Compassion CH (http://www.compassion.ch)
#    Releasing children from poverty in Jesus' name
#
#    The licence is in the file __manifest__.py
#
##############################################################################
from odoo import api, models


class AccountMoveLine(models.Model):
    _inherit = "account.move.line"

    @api.model
    def _received_donation_domain(self):
        """Donations whose money is received, for the barometer of a
        participant (event.registration._compute_amount_raised) and their
        donation list (MyEventsController.get_donations), so that both always
        select the same lines:
        - the product lines of a customer invoice or credit note that is paid,
          or of an invoice reversed by a credit note (the credit note then
          cancels it out);
        - the income lines of a bank statement line booked directly on the
          income account (reconciled without invoice), whose entry has no
          payment state. The bank journals reconcile in the "edit" mode, which
          books these lines on the move of the statement line.
        Sponsorships and gifts carry their contract and are left out. The
        donated amount of a line is -balance (company currency) or
        -amount_currency (line currency): a credit note or a bank refund
        reduces the total."""
        return [
            ("contract_id", "=", False),
            "|",
            "&",
            "&",
            ("move_id.move_type", "in", ("out_invoice", "out_refund", "out_receipt")),
            ("display_type", "=", "product"),
            ("payment_state", "in", ("paid", "reversed")),
            "&",
            "&",
            ("move_id.statement_line_id", "!=", False),
            ("parent_state", "=", "posted"),
            ("account_id.account_type", "in", ("income", "income_other")),
        ]
