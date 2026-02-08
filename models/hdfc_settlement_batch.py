from odoo import api, fields, models, _
from odoo.exceptions import UserError


class HdfcSettlementBatch(models.Model):
    _name = "hdfc.settlement.batch"
    _description = "HDFC Settlement Batch"
    _order = "settlement_date desc, id desc"

    # -------------------------------------------------------------------------
    # BASIC INFO
    # -------------------------------------------------------------------------
    name = fields.Char(required=True, default=lambda self: _("New"))
    settlement_date = fields.Date(required=True, string="Settlement Date")
    file_name = fields.Char(string="File Name")
    file_attachment_id = fields.Many2one("ir.attachment", string="Source File")
    company_id = fields.Many2one(
        "res.company",
        default=lambda self: self.env.company,
        required=True,
    )

    line_ids = fields.One2many(
        "hdfc.settlement.line", "batch_id", string="Lines"
    )

    currency_id = fields.Many2one(
        "res.currency",
        default=lambda self: self.env.company.currency_id,
        required=True,
    )

    # -------------------------------------------------------------------------
    # SUMMARY
    # -------------------------------------------------------------------------
    total_file_amount = fields.Monetary(
        string="File Total",
        currency_field="currency_id",
        readonly=True,
        compute="_compute_stats",
        store=True,
    )
    total_matched_amount = fields.Monetary(
        string="Matched Amount",
        currency_field="currency_id",
        readonly=True,
        compute="_compute_stats",
        store=True,
    )
    total_unmatched_amount = fields.Monetary(
        string="Unmatched Amount",
        currency_field="currency_id",
        readonly=True,
        compute="_compute_stats",
        store=True,
    )
    clearing_balance = fields.Monetary(
        string="Clearing Balance",
        currency_field="currency_id",
        readonly=True,
        compute="_compute_stats",
        store=True,
    )

    count_lines = fields.Integer(readonly=True, compute="_compute_stats", store=True)
    count_matched = fields.Integer(readonly=True, compute="_compute_stats", store=True)
    count_unmatched = fields.Integer(readonly=True, compute="_compute_stats", store=True)
    count_mismatch = fields.Integer(readonly=True, compute="_compute_stats", store=True)

    match_percent = fields.Float(
        string="% Matched",
        readonly=True,
        compute="_compute_stats",
        store=True,
    )

    state = fields.Selection(
        [
            ("draft", "Draft"),
            ("imported", "Imported"),
            ("matched", "Matched"),
            ("closed", "Closed"),
        ],
        default="draft",
    )

    # -------------------------------------------------------------------------
    # ACCOUNTING CONFIG
    # -------------------------------------------------------------------------
    settlement_journal_id = fields.Many2one(
        "account.journal",
        string="Settlement Journal",
        domain="[('type', 'in', ('general', 'cash', 'bank')), ('company_id', '=', company_id)]",
        help="Journal used to post per-line clearing entries (Clearing vs Receivable).",
    )
    bank_journal_id = fields.Many2one(
        "account.journal",
        string="Bank Journal",
        domain="[('type', '=', 'bank'), ('company_id', '=', company_id)]",
        help="Bank journal where batch total entry will be posted.",
    )
    clearing_account_id = fields.Many2one(
        "account.account",
        string="Clearing Account",
        help="Gateway / PG clearing account used as bridge between invoices and bank.",
    )

    # एकच bank entry save करायला
    batch_bank_move_id = fields.Many2one(
        "account.move",
        string="Batch Bank Move",
        readonly=True,
    )

    # -------------------------------------------------------------------------
    # COMPUTE
    # -------------------------------------------------------------------------
    @api.depends("line_ids.amount", "line_ids.status")
    def _compute_stats(self):
        for batch in self:
            lines = batch.line_ids
            batch.count_lines = len(lines)
            batch.total_file_amount = sum(lines.mapped("amount"))

            matched_lines = lines.filtered(lambda l: l.status == "matched")
            batch.total_matched_amount = sum(matched_lines.mapped("amount"))

            batch.total_unmatched_amount = (
                batch.total_file_amount - batch.total_matched_amount
            )
            batch.count_matched = len(matched_lines)
            batch.count_mismatch = len(
                lines.filtered(lambda l: l.status == "mismatch")
            )
            batch.count_unmatched = len(
                lines.filtered(lambda l: l.status in ("unmatched", "mismatch"))
            )
            batch.match_percent = (
                (batch.count_matched / batch.count_lines) * 100.0
                if batch.count_lines
                else 0.0
            )

            # PG Clearing account वर batch wise उरलेला balance
            batch.clearing_balance = batch.total_unmatched_amount

    def action_recompute_stats(self):
        self._compute_stats()

    # -------------------------------------------------------------------------
    # IMPORT WIZARD
    # -------------------------------------------------------------------------
    def action_open_import_wizard(self):
        self.ensure_one()
        return {
            "name": _("Import HDFC Settlement"),
            "type": "ir.actions.act_window",
            "res_model": "hdfc.settlement.import.wizard",
            "view_mode": "form",
            "target": "new",
            "context": {
                "default_settlement_date": self.settlement_date
                or fields.Date.context_today(self),
                "default_batch_id": self.id,
            },
        }

    # -------------------------------------------------------------------------
    # UTR → INVOICE MATCHING
    # -------------------------------------------------------------------------
    def _match_line(self, line):
        """UTR -> Invoice match logic for a single line."""
        if not line.utr_number:
            line.status = "unmatched"
            line.is_problem = True
            line.notes = "UTR missing"
            return

        AccountMove = self.env["account.move"]

        # सध्या invoice.ref == UTR असा match वापरतोय
        domain = [
            ("move_type", "=", "out_invoice"),
            ("state", "in", ("posted", "paid")),
            ("ref", "=", line.utr_number),
            ("company_id", "=", line.company_id.id),
        ]
        invoices = AccountMove.search(domain)

        if not invoices:
            line.status = "unmatched"
            line.is_problem = True
            line.notes = "Invoice not found for UTR %s" % line.utr_number
        elif len(invoices) > 1:
            line.status = "unmatched"
            line.is_problem = True
            line.notes = "Multiple invoices for UTR %s" % line.utr_number
        else:
            invoice = invoices[0]
            line.linked_invoice_id = invoice
            if abs(invoice.amount_total - line.amount) < 0.01:
                line.status = "matched"
                line.is_problem = False
                line.notes = False
            else:
                line.status = "mismatch"
                line.is_problem = True
                line.notes = "Invoice amount %s, settlement %s" % (
                    invoice.amount_total,
                    line.amount,
                )

    def action_find_invoices(self):
        for batch in self:
            for line in batch.line_ids.filtered(
                lambda l: l.status in ("pending", "unmatched", "mismatch")
            ):
                batch._match_line(line)
            batch.state = "matched"
        self.action_recompute_stats()

    def action_rescan_unmatched(self):
        for batch in self:
            for line in batch.line_ids.filtered(
                lambda l: l.status in ("unmatched", "mismatch", "pending")
            ):
                batch._match_line(line)
        self.action_recompute_stats()

    # -------------------------------------------------------------------------
    # ACCOUNTING HELPERS
    # -------------------------------------------------------------------------
    def _check_accounting_config(self):
        for batch in self:
            if not batch.settlement_journal_id:
                raise UserError(
                    _("Please set Settlement Journal on batch %s.") % batch.name
                )
            if not batch.clearing_account_id:
                raise UserError(
                    _("Please set Clearing Account on batch %s.") % batch.name
                )

    def _reconcile_invoice_with_move(self, invoice, move):
        """Invoice receivable line + move receivable line reconcile (Odoo 19 safe)."""

        # 1) Invoice वरची receivable line शोधा (Odoo 19: account_type वापरतो)
        invoice_recv_lines = invoice.line_ids.filtered(
            lambda l: not l.reconciled
            and getattr(l.account_id, "account_type", "") == "asset_receivable"
        )

        # account_type नसेल तर fallback: same partner ची unreconciled line
        if not invoice_recv_lines:
            invoice_recv_lines = invoice.line_ids.filtered(
                lambda l: not l.reconciled and l.partner_id == invoice.partner_id
            )

        if not invoice_recv_lines:
            return

        recv_account = invoice_recv_lines[0].account_id

        # 2) ह्याच accountवरील या move मधल्या lines
        move_recv_lines = move.line_ids.filtered(
            lambda l: not l.reconciled and l.account_id == recv_account
        )

        if move_recv_lines:
            (invoice_recv_lines + move_recv_lines).reconcile()

    # -------------------------------------------------------------------------
    # 1) PER-LINE SETTLEMENT ENTRY + INVOICE PAID
    # -------------------------------------------------------------------------
    def action_process_matched_lines(self):
        """
        ज्या lines वर invoice link आहे (आणि अजून settlement_move_id नाही)
        त्यांच्या साठी journal entry:
            DR Clearing
            CR Receivable (Customer)
        आणि invoice सोबत reconcile.
        """
        self._check_accounting_config()
        Move = self.env["account.move"]

        for batch in self:
            # status वर अवलंबून न राहता, लिंक असलेल्या सगळ्या lines process
            lines_to_process = batch.line_ids.filtered(
                lambda l: l.linked_invoice_id and not l.settlement_move_id
            )

            if not lines_to_process:
                continue

            for line in lines_to_process:
                invoice = line.linked_invoice_id
                partner = invoice.partner_id

                if invoice.state != "posted":
                    # Posted नसलेले invoice skip
                    continue

                move_vals = {
                    "date": batch.settlement_date or fields.Date.context_today(self),
                    "journal_id": batch.settlement_journal_id.id,
                    "ref": _("HDFC UTR %s / Batch %s / Inv %s")
                    % (line.utr_number or "-", batch.name, invoice.name),
                    "line_ids": [
                        # DR Clearing
                        (
                            0,
                            0,
                            {
                                "name": _("HDFC UTR %s") % (line.utr_number or ""),
                                "account_id": batch.clearing_account_id.id,
                                "debit": line.amount,
                                "credit": 0.0,
                            },
                        ),
                        # CR Receivable
                        (
                            0,
                            0,
                            {
                                "name": _("Invoice %s") % invoice.name,
                                "account_id": partner.property_account_receivable_id.id,
                                "partner_id": partner.id,
                                "debit": 0.0,
                                "credit": line.amount,
                            },
                        ),
                    ],
                }
                move = Move.create(move_vals)
                move.action_post()

                # Invoice receivable line सोबत reconcile
                self._reconcile_invoice_with_move(invoice, move)

                line.settlement_move_id = move.id
                line.invoice_paid = invoice.payment_state == "paid"
                if line.invoice_paid:
                    line.notes = (line.notes or "") + _(" | Invoice paid.")

    # -------------------------------------------------------------------------
    # 2) BATCH BANK ENTRY (FILE TOTAL)
    # -------------------------------------------------------------------------
    def action_create_batch_bank_entry(self):
        """
        Batch साठी एकच entry:
            DR Bank (File Total)
            CR Clearing (File Total)
        """
        Move = self.env["account.move"]

        for batch in self:
            if not batch.bank_journal_id:
                raise UserError(
                    _("Please set Bank Journal on batch %s.") % batch.name
                )
            if not batch.clearing_account_id:
                raise UserError(
                    _("Please set Clearing Account on batch %s.") % batch.name
                )

            if batch.batch_bank_move_id:
                raise UserError(
                    _("Batch bank move already exists for %s.") % batch.name
                )

            bank_account = batch.bank_journal_id.default_account_id
            if not bank_account:
                raise UserError(
                    _("Please set Default Account on bank journal %s.")
                    % batch.bank_journal_id.display_name
                )

            amount = batch.total_file_amount
            if not amount:
                raise UserError(_("File Total amount is zero on batch %s.") % batch.name)

            move_vals = {
                "date": batch.settlement_date or fields.Date.context_today(self),
                "journal_id": batch.bank_journal_id.id,
                "ref": _("HDFC Batch %s") % batch.name,
                "line_ids": [
                    # DR Bank
                    (
                        0,
                        0,
                        {
                            "name": _("HDFC Batch %s") % batch.name,
                            "account_id": bank_account.id,
                            "debit": amount,
                            "credit": 0.0,
                        },
                    ),
                    # CR Clearing
                    (
                        0,
                        0,
                        {
                            "name": _("HDFC Batch %s") % batch.name,
                            "account_id": batch.clearing_account_id.id,
                            "debit": 0.0,
                            "credit": amount,
                        },
                    ),
                ],
            }
            move = Move.create(move_vals)
            move.action_post()
            batch.batch_bank_move_id = move.id

    # -------------------------------------------------------------------------
    # 3) CLEARING AUTO-RECONCILE (पर-लाइन + batch entry)
    # -------------------------------------------------------------------------
    def action_reconcile_clearing(self):
        """
        Clearing account वर batch संबंधित सर्व lines auto-reconcile करा.
        (per-line settlement entries + batch bank entry)
        """
        MoveLine = self.env["account.move.line"]

        for batch in self:
            if not batch.clearing_account_id:
                raise UserError(
                    _("Please set Clearing Account on batch %s.") % batch.name
                )

            lines_to_reconcile = MoveLine.browse()

            # per-line settlement moves मधले clearing lines
            for line in batch.line_ids:
                if line.settlement_move_id:
                    lines_to_reconcile |= line.settlement_move_id.line_ids.filtered(
                        lambda l: l.account_id == batch.clearing_account_id
                        and not l.reconciled
                    )

            # batch bank move मधले clearing line
            if batch.batch_bank_move_id:
                lines_to_reconcile |= batch.batch_bank_move_id.line_ids.filtered(
                    lambda l: l.account_id == batch.clearing_account_id
                    and not l.reconciled
                )

            if lines_to_reconcile:
                lines_to_reconcile.reconcile()

    # -------------------------------------------------------------------------
    # 4) VIEW PG CLEARING LINES (REPORT)
    # -------------------------------------------------------------------------
    def action_view_clearing_lines(self):
        """या batch साठीच्या PG Clearing account च्या सगळ्या lines उघडा."""
        self.ensure_one()
        if not self.clearing_account_id:
            raise UserError(_("Please set Clearing Account on this batch."))

        MoveLine = self.env["account.move.line"]

        move_ids = []

        # per-line settlement moves
        for line in self.line_ids:
            if line.settlement_move_id:
                move_ids.append(line.settlement_move_id.id)

        # batch bank move
        if self.batch_bank_move_id:
            move_ids.append(self.batch_bank_move_id.id)

        if not move_ids:
            raise UserError(_("No accounting entries found for this batch yet."))

        domain = [
            ("account_id", "=", self.clearing_account_id.id),
            ("move_id", "in", list(set(move_ids))),
        ]

        return {
            "name": _("PG Clearing Lines - %s") % self.name,
            "type": "ir.actions.act_window",
            "res_model": "account.move.line",
            "view_mode": "list,form",
            "domain": domain,
            "target": "current",
        }
