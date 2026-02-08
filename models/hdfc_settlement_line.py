from odoo import api, fields, models, _


class HdfcSettlementLine(models.Model):
    _name = "hdfc.settlement.line"
    _description = "HDFC Settlement Line"
    _order = "id desc"

    batch_id = fields.Many2one(
        "hdfc.settlement.batch",
        string="Batch",
        required=True,
        ondelete="cascade",
    )
    company_id = fields.Many2one(
        "res.company",
        related="batch_id.company_id",
        store=True,
        readonly=True,
    )

    order_id_raw = fields.Char(string="Order / PG Ref (Raw)")
    utr_number = fields.Char(string="UTR (Extracted)")
    amount = fields.Monetary(string="Amount", currency_field="currency_id")
    net_amount = fields.Monetary(string="Net Amount", currency_field="currency_id")
    charges_amount = fields.Monetary(string="Charges", currency_field="currency_id")
    txn_date = fields.Date(string="Transaction Date")
    pg_status_raw = fields.Char(string="Status (Raw)")

    currency_id = fields.Many2one(
        "res.currency",
        related="batch_id.currency_id",
        store=True,
        readonly=True,
    )

    status = fields.Selection(
        [
            ("pending", "Pending"),
            ("matched", "Matched"),
            ("unmatched", "Unmatched"),
            ("mismatch", "Mismatch"),
            ("ignored", "Ignored"),
        ],
        default="pending",
        tracking=True,
    )
    is_problem = fields.Boolean(string="Needs Attention", default=False)
    notes = fields.Char(string="Notes")

    linked_invoice_id = fields.Many2one(
        "account.move",
        string="Invoice",
        domain=[("move_type", "=", "out_invoice")],
    )
    invoice_state = fields.Selection(
        related="linked_invoice_id.state",
        store=True,
        readonly=True,
    )
    customer_name = fields.Char(
        related="linked_invoice_id.partner_id.name", store=True, readonly=True
    )

    # -------------------------------------------------------------------------
    # ACCOUNTING LINK (NEW)
    # -------------------------------------------------------------------------
    settlement_move_id = fields.Many2one(
        "account.move",
        string="Settlement Move",
        readonly=True,
        help="Journal entry created to move amount to clearing and settle the invoice.",
    )
    invoice_paid = fields.Boolean(
        string="Invoice Paid",
        readonly=True,
        help="True once settlement move has reconciled the invoice.",
    )

    # -------------------------------------------------------------------------
    # ACTIONS
    # -------------------------------------------------------------------------
    def action_find_invoice(self):
        """Re-run auto matching for this line only."""
        for line in self:
            line.batch_id._match_line(line)
        return True

    def action_ignore(self):
        for line in self:
            line.status = "ignored"
            line.is_problem = True
            line.notes = line.notes or "Manually ignored"
        return True
