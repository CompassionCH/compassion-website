from datetime import timedelta
from unittest.mock import patch

from odoo import Command, fields
from odoo.tests import TransactionCase


class OptionalPlanMixin:
    """For tests of the base checkout, whose Sponsorship Plus is an optional
    checkbox: a country module that makes the sponsor choose a plan
    (new.sponsorship.wizard._my2_plan_required) is switched off for them.
    List it before the test case class."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.startClassPatcher(
            patch.object(
                type(cls.env["new.sponsorship.wizard"]),
                "_my2_plan_required",
                return_value=False,
            )
        )


class DigitalSeamCase(TransactionCase):
    """Shared fixtures for the digital-payment seam.

    Also used by provider-specific extension modules (e.g. the Nordic
    Adyen adapter) to test their overrides against the same engine setup.
    """

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env["res.company"].create({"name": "Digital Seam Test Co"})
        cls.partner = cls.env["res.partner"].create({"name": "Digital Seam Sponsor"})
        cls.pay_method = cls.env.ref("my_compassion.payment_method_psp_token")
        cls.mode = cls.env["account.payment.mode"].create(
            {
                "name": "Digital Seam Test Mode",
                "company_id": cls.company.id,
                "bank_account_link": "variable",
                "payment_method_id": cls.pay_method.id,
                "payment_order_ok": False,
            }
        )

    def _available_child(self):
        """Any child, made available and unreserved: a wizard only finishes
        on such a child (see new.sponsorship.wizard._my2_child_still_available),
        and which states the instance's own children sit in is not what the
        callers test."""
        child = self.env["compassion.child"].search([], limit=1)
        self.assertTrue(child, "the database needs a child")
        child.write(
            {
                "state": child._available_states()[0],
                "website_reservation_date": False,
                "website_reservation_id": False,
            }
        )
        return child

    @staticmethod
    def _answer_every_step(wizard):
        """Put the wizard past its last step, as the step route leaves it
        once the sponsor answered them all: only then may it finish."""
        wizard.current_step_idx = wizard.n_steps
        return wizard

    def _make_digital_contract(self, child=None, company=None):
        """A contract on a provider-backed mode, in a company with a working
        sale accounting setup, with a plain product line. Child-less (no
        GMC) unless a child is passed.

        Without a company the first company that has sale accounting is
        used. Passing a company builds the whole provider and mode chain in
        that company instead, which lets a caller stage several companies
        for multi-company charge tests.
        """
        if company is None:
            journal = self.env["account.journal"].search(
                [("type", "=", "sale")], limit=1
            )
            self.assertTrue(
                journal, "the database needs one company with sale accounting"
            )
            company = journal.company_id
        else:
            journal = self.env["account.journal"].search(
                [("type", "=", "sale"), ("company_id", "=", company.id)], limit=1
            )
            self.assertTrue(journal, "the test company needs sale accounting")
        bank_journal = self.env["account.journal"].search(
            [("type", "=", "bank"), ("company_id", "=", company.id)], limit=1
        )
        # the payment chain needs an account.payment.method matching the
        # provider code to build the journal's payment method line
        if not self.env["account.payment.method"].search(
            [("code", "=", "none"), ("payment_type", "=", "inbound")]
        ):
            self.env["account.payment.method"].sudo().create(
                {"name": "Demo", "code": "none", "payment_type": "inbound"}
            )
        provider = self.env["payment.provider"].create(
            {
                "name": "Digital Seam Pay Provider",
                "code": "none",
                "company_id": company.id,
                "journal_id": bank_journal.id,
                "state": "test",
            }
        )
        provider._ensure_payment_method_line()
        mode = self.env["account.payment.mode"].create(
            {
                "name": "Digital Seam Pay Mode",
                "company_id": company.id,
                "bank_account_link": "variable",
                "payment_method_id": self.pay_method.id,
                "payment_order_ok": False,
                "payment_provider_id": provider.id,
            }
        )
        partner = self.env["res.partner"].create(
            {
                "name": "Digital Seam Payer",
                "country_id": self.env.ref("base.se").id,
            }
        )
        group = self.env["recurring.contract.group"]._find_or_create_group(
            partner, company, mode
        )
        product = self.env["product.product"].search(
            [
                ("default_code", "=", "sponsorship"),
                ("company_id", "in", [company.id, False]),
            ],
            limit=1,
        )
        self.assertTrue(product, "the database needs the sponsorship product")
        vals = {
            "partner_id": partner.id,
            "group_id": group.id,
            "type": "O",
            "contract_line_ids": [
                Command.create({"product_id": product.id, "amount": 100, "quantity": 1})
            ],
        }
        if child:
            vals.update({"type": "S", "child_id": child.id})
        return self.env["recurring.contract"].with_context(no_upsert=True).create(vals)

    def _providers_the_group_cannot_charge_with(self, group):
        """{reason: provider} for providers whose cards a group never takes:
        another provider than its payment mode's, or one of another
        company."""
        other_company = self.env["res.company"].create(
            {"name": "Digital Seam Other Company"}
        )
        return {
            reason: self.env["payment.provider"].create(
                {
                    "name": f"Digital Seam {reason} provider",
                    "code": "none",
                    "company_id": company.id,
                    "state": "test",
                }
            )
            for reason, company in (
                ("another", group.company_id),
                ("foreign", other_company),
            )
        }

    def _move_to_another_company(self, group):
        """Put the group, without its card, in another company than its
        payment mode and provider. The ORM refuses that: forced, so that only
        the company tells a card the group cannot be charged with."""
        group.payment_token_id = False
        other_company = self.env["res.company"].create(
            {"name": "Digital Seam Moved Company"}
        )
        self.env.flush_all()
        self.env.cr.execute(
            "UPDATE recurring_contract_group SET company_id = %s WHERE id = %s",
            [other_company.id, group.id],
        )
        self.env.invalidate_all()

    def _make_chargeable_invoice(self, company=None):
        """An active-cycle situation for the charge cron: a digital contract
        with a posted, due, unpaid invoice and a saved token on its group.

        A company routes the whole chain into that company so several
        companies can be staged in one batch.
        """
        contract = self._make_digital_contract(company=company)
        invoice = contract._ensure_first_invoice()
        invoice.invoice_date_due = fields.Date.today() - timedelta(days=1)
        provider = contract.payment_mode_id.payment_provider_id
        # payment methods are inactive until a provider activates them: this
        # one exists on every database
        method = self.env.ref("payment.payment_method_unknown")
        token = self.env["payment.token"].create(
            {
                "provider_id": provider.id,
                "payment_method_id": method.id,
                "partner_id": contract.partner_id.id,
                "provider_ref": f"digital-seam-charge-{contract.id}",
                "payment_details": "4242",
            }
        )
        contract.group_id.payment_token_id = token
        return contract, invoice, token

    def _run_charge_cron(self, send_behaviour):
        with patch.object(
            self.registry["payment.transaction"],
            "_send_payment_request",
            send_behaviour,
        ):
            self.env["recurring.contract.group"]._cron_charge_digital_invoices()
