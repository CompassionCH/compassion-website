from datetime import date

from lxml import html

from odoo import Command
from odoo.tests import HttpCase, new_test_user, tagged


@tagged("post_install", "-at_install")
class TestDonationHistory(HttpCase):
    """The donation history lists a donation paid by bank transfer once, with
    or without an invoice."""

    @classmethod
    def setUpClass(cls):
        """Own accounts, journals, product and donor. The books of the company
        are opened first: Odoo moves an entry dated in a locked period after
        it. A hard lock cannot be lifted: the tests need a company without one
        in the periods they use."""
        super().setUpClass()
        company = cls.env.company
        company.write(
            {
                "fiscalyear_lock_date": False,
                "sale_lock_date": False,
                "purchase_lock_date": False,
            }
        )
        cls.income, cls.receivable, cls.bank = (
            cls.env["account.account"].create(
                {
                    "name": f"History test {account_type}",
                    "code": code,
                    "account_type": account_type,
                    "reconcile": account_type == "asset_receivable",
                    "company_ids": [Command.set(company.ids)],
                }
            )
            for code, account_type in (
                ("HISTI", "income"),
                ("HISTR", "asset_receivable"),
                ("HISTB", "asset_cash"),
            )
        )
        cls.sale_journal, cls.bank_journal = cls.env["account.journal"].create(
            [
                {
                    "name": f"History test {kind}",
                    "code": code,
                    "type": kind,
                    "company_id": company.id,
                    "default_account_id": account.id,
                }
                for kind, code, account in (
                    ("sale", "HISTS", cls.income),
                    ("bank", "HISTK", cls.bank),
                )
            ]
        )
        cls.fund = cls.env["product.product"].create(
            {
                "name": "History test fund",
                "categ_id": cls.env["product.category"]
                .create({"name": "History test"})
                .id,
                "type": "service",
                "taxes_id": False,
            }
        )
        cls.donor_user = new_test_user(
            cls.env,
            login="donation_history_donor",
            password="donation_history_donor",
            groups="base.group_portal",
        )
        cls.donor = cls.donor_user.partner_id
        cls.donor.property_account_receivable_id = cls.receivable

    @classmethod
    def _invoice(cls, day, amount):
        invoice = cls.env["account.move"].create(
            {
                "move_type": "out_invoice",
                "partner_id": cls.donor.id,
                "journal_id": cls.sale_journal.id,
                "invoice_date": day,
                "invoice_line_ids": [
                    Command.create(
                        {
                            "product_id": cls.fund.id,
                            "quantity": 1,
                            "price_unit": amount,
                            "account_id": cls.income.id,
                            "tax_ids": False,
                        }
                    )
                ],
            }
        )
        invoice.action_post()
        return invoice

    @classmethod
    def _transfer(cls, day, amount, invoice=None):
        """A bank transfer for the fund: a donation of its own, or the payment
        of the invoice, whose bank line holds the product too."""
        account = cls.receivable if invoice else cls.income
        statement_line = cls.env["account.bank.statement.line"].create(
            {
                "journal_id": cls.bank_journal.id,
                "date": day,
                "payment_ref": "Transfer",
                "partner_id": cls.donor.id,
                "amount": amount,
                "counterpart_account_id": account.id,
            }
        )
        line = statement_line.move_id.line_ids.filtered("credit")
        line.write({"product_id": cls.fund.id, "account_id": account.id})
        if invoice:
            due = invoice.line_ids.filtered(lambda li: li.account_id == cls.receivable)
            (line + due).reconcile()

    def _history(self, **params):
        """The (date, amount) rows the donor sees, most recent first."""
        self.authenticate("donation_history_donor", "donation_history_donor")
        result = self.make_jsonrpc_request("/my2/donations/history", params)
        rows = html.fromstring(result["html"]).xpath(
            "//div[@id='donation_history_rows']/div"
        )
        cells = [
            [" ".join(cell.text_content().split()) for cell in row.xpath("./div")]
            for row in rows
        ]
        return [
            (cell[0], float("".join(c for c in cell[-1] if c.isdigit() or c == ".")))
            for cell in cells
        ]

    def test_transfer_that_pays_an_invoice_is_listed_once(self):
        self._transfer(date(2025, 3, 10), 101, self._invoice(date(2025, 3, 1), 101))
        self.assertEqual(self._history(), [("2025-03-10", 101)])

    def test_transfer_without_invoice_is_listed(self):
        self._transfer(date(2025, 4, 10), 73)
        self.assertEqual(self._history(), [("2025-04-10", 73)])

    def test_pages_count_each_donation_once(self):
        self._transfer(date(2025, 3, 10), 101, self._invoice(date(2025, 3, 1), 101))
        self._transfer(date(2025, 4, 10), 73)
        self.assertEqual(self._history(invoice_per_page=1), [("2025-04-10", 73)])
        self.assertEqual(
            self._history(invoice_page=2, invoice_per_page=1), [("2025-03-10", 101)]
        )
        self.assertEqual(self._history(invoice_page=3, invoice_per_page=1), [])

    def test_part_payment_is_listed_once_the_invoice_is_paid(self):
        invoice = self._invoice(date(2025, 3, 1), 101)
        self._transfer(date(2025, 3, 10), 40, invoice)
        self.assertEqual(self._history(), [])
        self._transfer(date(2025, 5, 10), 61, invoice)
        self.assertEqual(self._history(), [("2025-05-10", 101)])
