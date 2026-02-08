{
    "name": "QuickPay HDFC Settlement",
    "summary": "Daily matching of HDFC PG settlement file with wallet top-up invoices using UTR",
    "version": "19.0.1.0.0",
    "author": "QuickPay / Bhagavan",
    "license": "LGPL-3",
    "category": "Accounting",
    "depends": ["account"],
    "data": [
    "security/hdfc_settlement_security.xml",
    "security/ir.model.access.csv",
    "views/hdfc_settlement_profile_views.xml",
    "views/hdfc_settlement_import_wizard_views.xml",
    "views/hdfc_settlement_batch_views.xml",
    "views/hdfc_settlement_line_views.xml",
    "views/hdfc_settlement_menu.xml",
],
    "installable": True,
    "application": True,
}

