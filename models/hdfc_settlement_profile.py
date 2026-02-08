from odoo import models, fields

class HDFCSettlementProfile(models.Model):
    _name = "hdfc.settlement.profile"
    _description = "HDFC Settlement Profile"
    _rec_name = "name"

    # -------------------------
    # Basic
    # -------------------------
    name = fields.Char(
        string="Profile Name",
        required=True
    )

    # -------------------------
    # Accounting Configuration
    # -------------------------
    settlement_journal_id = fields.Many2one(
        comodel_name="account.journal",
        string="Settlement Journal",
        domain=[("type", "=", "general")],
        required=True
    )

    bank_journal_id = fields.Many2one(
        comodel_name="account.journal",
        string="Bank Journal",
        domain=[("type", "=", "bank")],
        required=True
    )

    clearing_account_id = fields.Many2one(
        comodel_name="account.account",
        string="PG Clearing Account",
        required=True
    )

    # -------------------------
    # Column Mapping
    # -------------------------
    map_order_id = fields.Char(string="Order ID Column")
    map_amount = fields.Char(string="Amount Column")
    map_net_amount = fields.Char(string="Net Amount Column")
    map_msf_amount = fields.Char(string="MSF Column")
    map_transaction_date = fields.Char(string="Transaction Request Date Column")
    map_settlement_date = fields.Char(string="Settlement Date Column")
    map_dr_cr = fields.Char(string="CR/DR Column")