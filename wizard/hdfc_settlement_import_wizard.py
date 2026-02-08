# -*- coding: utf-8 -*-
# quickpay_hdfc_settlement/wizard/hdfc_settlement_import_wizard.py

import base64
import json
from io import BytesIO

from odoo import api, fields, models, _
from odoo.exceptions import UserError

try:
    import openpyxl
except Exception:
    openpyxl = None


class HdfcSettlementImportWizard(models.TransientModel):
    _name = "hdfc.settlement.import.wizard"
    _description = "HDFC Settlement Import Wizard"

    # Basic fields referenced by the view
    batch_name = fields.Char(string="Batch Name")
    filename = fields.Char(string="Filename", readonly=True)

    # UI mapping fields referenced by the view (map_*)
    map_order_id = fields.Char(string="Map Order ID", help="Column name or index for Order ID")
    map_transaction_amount = fields.Char(string="Map Transaction Amount", help="Column name or index for Transaction Amount")
    map_net_amount = fields.Char(string="Map Net Amount", help="Column name or index for Net Amount")
    map_msf_amount = fields.Char(string="Map MSF Amount", help="Column name or index for MSF / Charges")
    map_transaction_date = fields.Char(string="Map Transaction Date", help="Column name or index for Transaction Date")
    map_transaction_time = fields.Char(string="Map Transaction Time", help="Column name or index for Transaction Time")
    map_cr_dr = fields.Char(string="Map CR / DR", help="Column name or index for CR / DR")

    # Other fields used by the import logic
    settlement_date = fields.Date(string="Settlement Date", required=True, default=fields.Date.context_today)
    data_file = fields.Binary(string="Settlement File", required=True)
    header_json = fields.Text(string="File Headers (JSON)", readonly=True)

    # column mapping (default HDFC Excel header names – user can change)
    order_ref_col = fields.Char(string="Order / Ref Column", default="Order ID")
    amount_col = fields.Char(string="Amount Column", default="Transaction Amount")
    net_amount_col = fields.Char(string="Net Amount Column", default="Net Amount")
    charges_col = fields.Char(string="Charges Column", default="MSF Amount")
    txn_date_col = fields.Char(string="Txn Date Column", default="Transaction Req Date")
    status_col = fields.Char(string="Status Column", default="CR / DR")

    # ---------------------------------------------------------------------
    # Helpers
    # ---------------------------------------------------------------------
    def _ensure_openpyxl(self):
        if openpyxl is None:
            raise UserError(
                _(
                    "Python library 'openpyxl' is not installed in Odoo's Python "
                    "environment. Install it (pip install openpyxl) and restart Odoo."
                )
            )

    def _extract_headers_from_excel(self, content_bytes):
        self._ensure_openpyxl()
        try:
            wb = openpyxl.load_workbook(filename=BytesIO(content_bytes), read_only=True, data_only=True)
            sheet = wb.worksheets[0]
        except Exception as e:
            raise UserError(_("Could not open Excel file: %s") % e)

        for row in sheet.iter_rows(min_row=1, max_row=10, values_only=True):
            if row and any(cell not in (None, "") for cell in row):
                headers = ["" if c is None else str(c).strip() for c in row]
                while headers and headers[-1] == "":
                    headers.pop()
                return headers
        return []

    def _parse_float(self, val):
        if val is None or val == "":
            return 0.0
        if isinstance(val, (int, float)):
            return float(val)
        s = str(val).replace(",", "").strip()
        try:
            return float(s)
        except Exception:
            return 0.0

    def _extract_utr(self, raw):
        if not raw:
            return False
        value = str(raw).strip()
        if "!" in value:
            value = value.split("!", 1)[1]
        digits = "".join(ch for ch in value if ch.isdigit())
        return digits or value

    @api.onchange("data_file", "filename")
    def _onchange_data_file(self):
        if not self.data_file:
            self.header_json = False
            return
        content = base64.b64decode(self.data_file)
        headers = self._extract_headers_from_excel(content)
        self.header_json = json.dumps(headers, ensure_ascii=False)

    # ---------------------------------------------------------------------
    # Main import action
    # ---------------------------------------------------------------------
    def action_import_file(self):
        self.ensure_one()

        if not self.data_file:
            raise UserError(_("Please upload a settlement file."))

        batch_model = "hdfc.settlement.batch"
        ctx = self.env.context or {}
        batch = None
        if ctx.get("active_model") == batch_model and ctx.get("active_id"):
            batch = self.env[batch_model].browse(ctx["active_id"])
        if not batch or not batch.exists():
            batch = self.env[batch_model].create({
                "name": _("Batch %s") % fields.Date.to_string(self.settlement_date),
                "settlement_date": self.settlement_date,
                "file_name": self.filename,
            })

        content = base64.b64decode(self.data_file)
        headers = self._extract_headers_from_excel(content)
        if not headers:
            raise UserError(_("Could not detect header row in the Excel file. Check that first row contains column names."))

        header_index = {h: i for i, h in enumerate(headers)}

        def _get_val(row_values, col_name, default=None):
            if not col_name:
                return default
            idx = header_index.get(col_name)
            if idx is None or idx >= len(row_values):
                return default
            return row_values[idx]

        # validate mapping
        for field_name, label in [
            ("order_ref_col", _("Order / Ref Column")),
            ("amount_col", _("Amount Column")),
        ]:
            header_name = getattr(self, field_name) or ""
            if not header_name:
                raise UserError(_("%s is mandatory. Please type header name as in File Headers (JSON).") % label)
            if header_name not in header_index:
                raise UserError(_("%s ('%s') is not a valid header. Available headers: %s") % (label, header_name, ", ".join(headers)))

        for field_name, label in [
            ("net_amount_col", _("Net Amount Column")),
            ("charges_col", _("Charges Column")),
            ("txn_date_col", _("Txn Date Column")),
            ("status_col", _("Status Column")),
        ]:
            header_name = getattr(self, field_name) or ""
            if header_name and header_name not in header_index:
                raise UserError(_("%s ('%s') is not a valid header. Available headers: %s") % (label, header_name, ", ".join(headers)))

        self._ensure_openpyxl()
        wb = openpyxl.load_workbook(filename=BytesIO(content), read_only=True, data_only=True)
        sheet = wb.worksheets[0]
        rows = sheet.iter_rows(values_only=True)

        try:
            next(rows)
        except StopIteration:
            raise UserError(_("The Excel file does not contain any data rows."))

        Line = self.env["hdfc.settlement.line"]
        created = 0

        for row in rows:
            if not row or all(c in (None, "") for c in row):
                continue

            order_raw = _get_val(row, self.order_ref_col)
            amount_val = self._parse_float(_get_val(row, self.amount_col))
            net_val = self._parse_float(_get_val(row, self.net_amount_col))
            charges_val = self._parse_float(_get_val(row, self.charges_col))
            txn_date_val = _get_val(row, self.txn_date_col)
            status_raw = _get_val(row, self.status_col)

            utr = self._extract_utr(order_raw)

            vals = {
                "batch_id": batch.id,
                "order_id_raw": order_raw or "",
                "utr_number": utr or "",
                "amount": amount_val,
                "net_amount": net_val,
                "charges_amount": charges_val,
                "status": "pending",
                "is_problem": False,
                "pg_status_raw": status_raw or "",
            }

            if txn_date_val:
                if hasattr(txn_date_val, "date"):
                    vals["txn_date"] = txn_date_val.date() if hasattr(txn_date_val, "date") else txn_date_val
                else:
                    try:
                        vals["txn_date"] = fields.Date.to_date(str(txn_date_val))
                    except Exception:
                        vals["txn_date"] = False

            Line.create(vals)
            created += 1

        batch.settlement_date = self.settlement_date
        if not batch.file_name and self.filename:
            batch.file_name = self.filename
        batch.state = "imported"
        try:
            batch.action_recompute_stats()
        except Exception:
            pass

        msg = _("Imported %d settlement lines.") % created
        return {
            "type": "ir.actions.act_window",
            "res_model": "hdfc.settlement.batch",
            "view_mode": "form",
            "res_id": batch.id,
            "target": "current",
            "context": {"default_notes": msg},
        }