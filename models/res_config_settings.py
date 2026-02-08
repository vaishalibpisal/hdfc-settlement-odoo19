from odoo import fields, models


class ResConfigSettings(models.TransientModel):
    _inherit = "res.config.settings"

    hdfc_map_order_ref_col = fields.Char(string="HDFC Order/Ref Column")
    hdfc_map_amount_col = fields.Char(string="HDFC Amount Column")
    hdfc_map_net_amount_col = fields.Char(string="HDFC Net Amount Column")
    hdfc_map_charges_col = fields.Char(string="HDFC Charges Column")
    hdfc_map_txn_date_col = fields.Char(string="HDFC Txn Date Column")
    hdfc_map_status_col = fields.Char(string="HDFC Status Column")

    def set_values(self):
        super().set_values()
        params = self.env["ir.config_parameter"].sudo()
        params.set_param("hdfc_map_order_ref_col", self.hdfc_map_order_ref_col or "")
        params.set_param("hdfc_map_amount_col", self.hdfc_map_amount_col or "")
        params.set_param("hdfc_map_net_amount_col", self.hdfc_map_net_amount_col or "")
        params.set_param("hdfc_map_charges_col", self.hdfc_map_charges_col or "")
        params.set_param("hdfc_map_txn_date_col", self.hdfc_map_txn_date_col or "")
        params.set_param("hdfc_map_status_col", self.hdfc_map_status_col or "")

    def get_values(self):
        res = super().get_values()
        params = self.env["ir.config_parameter"].sudo()
        res.update(
            hdfc_map_order_ref_col=params.get_param("hdfc_map_order_ref_col", ""),
            hdfc_map_amount_col=params.get_param("hdfc_map_amount_col", ""),
            hdfc_map_net_amount_col=params.get_param("hdfc_map_net_amount_col", ""),
            hdfc_map_charges_col=params.get_param("hdfc_map_charges_col", ""),
            hdfc_map_txn_date_col=params.get_param("hdfc_map_txn_date_col", ""),
            hdfc_map_status_col=params.get_param("hdfc_map_status_col", ""),
        )
        return res
