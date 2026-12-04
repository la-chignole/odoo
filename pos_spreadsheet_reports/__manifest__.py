# -*- coding: utf-8 -*-
{
    "name": "PoS Spreadsheet Reports",
    "summary": "Remplit des modèles de tableur (.xlsx) avec les ventes, paiements, "
               "sessions et mouvements de caisse du point de vente.",
    "version": "19.0.1.0.0",
    "category": "Point of Sale",
    "description": """
Exports tableur sans code
=========================

Odoo écrit des tables de données brutes (ventes, paiements, ventes par
paiement, sessions, mouvements de caisse) dans un modèle .xlsx ; tous les
calculs sont faits par les formules du modèle (SOMME.SI.ENS...). 

Voir doc/GUIDE.md.
""",
    "author": "contact@lachignole.org",
    "depends": ["point_of_sale"],
    "external_dependencies": {"python": ["openpyxl"]},
    "data": [
        "security/ir.model.access.csv",
        "views/pos_spreadsheet_template_views.xml",
        "wizards/pos_spreadsheet_export_wizard_views.xml",
        "views/menu.xml",
        "data/pos_spreadsheet_templates.xml",
    ],
    "installable": True,
    "application": False,
    "license": "LGPL-3",
}
