#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Regenerate the example templates in data/templates/ (needs openpyxl).

    python3 tools/build_example_templates.py

Not used by Odoo at run time: the generated .xlsx files are committed and
loaded by data/pos_spreadsheet_templates.xml. Formulas are built from the
table definitions (column_ref), so re-run this after changing a table's
columns. Everything a user may want to adapt (category names, payment
method names) is a plain cell value they can retype, never inside a formula.
"""

import importlib.util
import os
import sys
import types

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font
from openpyxl.utils import get_column_letter

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _load_specs():
    """Import utils/ and the table definitions without Odoo installed: only
    the TableSpec constants are needed, not the row functions."""
    package = types.ModuleType("pssr")
    package.__path__ = [ROOT]
    sys.modules["pssr"] = package
    for name in ("utils", "utils.workbook_filler", "utils.starter"):
        spec = importlib.util.spec_from_file_location(
            "pssr." + name, os.path.join(ROOT, *name.split(".")) + (
                "/__init__.py" if name == "utils" else ".py"))
        module = importlib.util.module_from_spec(spec)
        sys.modules["pssr." + name] = module
        spec.loader.exec_module(module)
    # data_tables imports pytz and odoo-free modules only at top level.
    models = types.ModuleType("pssr.models")
    models.__path__ = [os.path.join(ROOT, "models")]
    sys.modules["pssr.models"] = models
    spec = importlib.util.spec_from_file_location(
        "pssr.models.data_tables", os.path.join(ROOT, "models", "data_tables.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return {s.key: s for s in module.SPECS}, sys.modules["pssr.utils.starter"]


SPECS, STARTER = _load_specs()
ref = STARTER.column_ref
TITLE, BOLD, MONEY = STARTER.TITLE, STARTER.BOLD, STARTER.MONEY
header_row = STARTER.header_row
VENTES, PAIEMENTS = SPECS["ventes"], SPECS["paiements"]
VPP, SESSIONS, MOUVEMENTS = SPECS["ventes_par_paiement"], SPECS["sessions"], SPECS["mouvements_caisse"]

FIRST_MONTH_ROW = 8


def period_header(sheet, title):
    sheet["A1"] = title
    sheet["A1"].font = TITLE
    sheet["A2"] = "Période du"
    sheet["B2"] = "{{date_debut}}"
    sheet["C2"] = "au"
    sheet["D2"] = "{{date_fin}}"
    sheet["A3"] = "Généré le"
    sheet["B3"] = "{{date_export}}"


def month_rows(sheet, first_row=FIRST_MONTH_ROW, count=12):
    """Column A: one month per row from the period's start, blank past its
    end; columns B/C: that month's year and number (hidden helpers)."""
    for offset in range(count):
        row = first_row + offset
        sheet.cell(row=row, column=1, value=(
            '=IF(EDATE(DATE(YEAR($B$2),MONTH($B$2),1),{n})>$D$2,"",'
            'EDATE(DATE(YEAR($B$2),MONTH($B$2),1),{n}))').format(n=offset)
        ).number_format = "MMMM YYYY"
        sheet.cell(row=row, column=2, value='=IF($A{r}="","",YEAR($A{r}))'.format(r=row))
        sheet.cell(row=row, column=3, value='=IF($A{r}="","",MONTH($A{r}))'.format(r=row))
    sheet.column_dimensions["A"].width = 18
    sheet.column_dimensions["B"].hidden = True
    sheet.column_dimensions["C"].hidden = True
    return range(first_row, first_row + count)


def when(row, formula):
    """Blank on a month row past the period's end, else the formula."""
    return '=IF($A{r}="","",{f})'.format(r=row, f=formula)


def by_month(spec, value_label, row, *criteria):
    """SUMIFS(<value column>, Année, B<row>, Mois, C<row>, *criteria)."""
    parts = [ref(spec, value_label), ref(spec, "Année"), "$B%d" % row, ref(spec, "Mois"), "$C%d" % row]
    for label, criterion in criteria:
        parts += [ref(spec, label), criterion]
    return "SUMIFS(%s)" % ",".join(parts)


def total_row(sheet, row, first, last, columns, label="Total"):
    sheet.cell(row=row, column=1, value=label).font = BOLD
    for col in columns:
        letter = get_column_letter(col)
        cell = sheet.cell(row=row, column=col, value="=SUM(%s%d:%s%d)" % (letter, first, letter, last))
        cell.font = BOLD
        cell.number_format = sheet.cell(row=first, column=col).number_format


def save(workbook, data_specs, filename):
    for spec in data_specs:
        workbook.create_sheet(spec.title)
    path = os.path.join(ROOT, "data", "templates", filename)
    workbook.save(path)
    print("wrote", path)


# -- 1. Synthèse comptable mensuelle (≈ EXPORT COMPTA MENSUEL) ----------------------

def build_compta():
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Synthèse"
    period_header(sheet, "Synthèse comptable mensuelle")
    sheet["F2"] = "Catégorie des adhésions :"
    sheet["H2"] = "Adhésion"
    sheet["F3"] = "Modifiez les noms en bleu (catégorie, moyens de paiement) s'ils diffèrent dans Odoo."
    sheet["F3"].font = Font(italic=True)
    sheet["H2"].font = Font(color="1F4E79", bold=True)

    methods = ["Espèces", "Chèque", "Carte"]
    fields = ["Encaissé réel", "Recette Adhésion", "Recette Services", "Recette Produits", "Écart"]
    months = month_rows(sheet)
    header = FIRST_MONTH_ROW - 1
    sheet.cell(row=header, column=1, value="Mois").font = BOLD
    col = 4
    money_cols = []
    for method in methods:
        name_cell = sheet.cell(row=header - 1, column=col, value=method)
        name_cell.font = Font(color="1F4E79", bold=True, size=12)
        method_ref = "%s$%d" % (get_column_letter(col), header - 1)
        header_row(sheet, header, fields, start_col=col)
        enc, adh, srv, prd, ecart = range(col, col + 5)
        for row in months:
            adh_crit = '"*"&$H$2&"*"'
            total = by_month(VPP, "Montant TTC", row, ("Moyen de paiement", method_ref))
            values = {
                enc: by_month(PAIEMENTS, "Montant", row, ("Moyen de paiement", method_ref)),
                adh: by_month(VPP, "Montant TTC", row, ("Moyen de paiement", method_ref),
                              ("Catégories", adh_crit)),
                srv: by_month(VPP, "Montant TTC", row, ("Moyen de paiement", method_ref),
                              ("Type", '"Service"'), ("Catégories", '"<>*"&$H$2&"*"')),
                prd: "%s-%s%d-%s%d" % (total, get_column_letter(adh), row, get_column_letter(srv), row),
                ecart: "%s%d-(%s%d+%s%d+%s%d)" % (
                    get_column_letter(enc), row, get_column_letter(adh), row,
                    get_column_letter(srv), row, get_column_letter(prd), row),
            }
            for c, formula in values.items():
                sheet.cell(row=row, column=c, value=when(row, formula)).number_format = MONEY
        money_cols += list(range(col, col + 5))
        col += 5

    # Cash taken out of the till, and grand totals.
    sorties, total_enc = col, col + 1
    header_row(sheet, header, ["Sorties de caisse", "Total encaissé"], start_col=col)
    enc_cols = [4 + 5 * i for i in range(len(methods))]
    for row in months:
        sheet.cell(row=row, column=sorties, value=when(
            row, by_month(MOUVEMENTS, "Montant", row, ("Type", '"Sortie"')))).number_format = MONEY
        sheet.cell(row=row, column=total_enc, value=when(
            row, "+".join("%s%d" % (get_column_letter(c), row) for c in enc_cols))).number_format = MONEY
    money_cols += [sorties, total_enc]
    total_row(sheet, months[-1] + 1, months[0], months[-1], money_cols)
    for c in money_cols:
        sheet.column_dimensions[get_column_letter(c)].width = 15
    sheet.freeze_panes = "D%d" % FIRST_MONTH_ROW

    notes = months[-1] + 3
    for i, text in enumerate([
        "Encaissé réel : paiements reçus (monnaie rendue déduite). Recettes : ventes du mois, "
        "réparties entre moyens de paiement au prorata quand un ticket est payé de plusieurs façons.",
        "Écart : encaissé réel moins recettes -- normalement 0 ; sinon, vérifier le mois à la main.",
        "Le détail est dans les feuilles Sessions, Paiements, Ventes par paiement et Mouvements de caisse.",
    ]):
        sheet.cell(row=notes + i, column=1, value=text).font = Font(italic=True)

    save(workbook, [SESSIONS, PAIEMENTS, VPP, MOUVEMENTS], "synthese_comptable_mensuelle.xlsx")


# -- 2. Statistiques des ventes (≈ STATS) -----------------------------------------------

def build_stats():
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Statistiques"
    period_header(sheet, "Statistiques des ventes par catégorie")
    sheet["F2"] = "Les noms de catégories en bleu sont modifiables (ajoutez-en en copiant une colonne)."
    sheet["F2"].font = Font(italic=True)

    categories = ["Adhésion", "Outilthèque", "Mutualisation d'atelier", "Atelier"]
    months = month_rows(sheet)
    header = FIRST_MONTH_ROW - 1
    sheet.cell(row=header, column=1, value="Mois").font = BOLD

    def block(start_col, title, value_label, number_format):
        sheet.cell(row=header - 2, column=start_col, value=title).font = Font(bold=True, size=12)
        total_col = start_col
        header_row(sheet, header, ["Total"], start_col=total_col)
        cols = [total_col]
        for i, category in enumerate(categories, start=1):
            col = start_col + i
            cell = sheet.cell(row=header, column=col, value=category)
            cell.font = Font(color="1F4E79", bold=True)
            cell.alignment = Alignment(wrap_text=True)
            cols.append(col)
        other_col = start_col + len(categories) + 1
        header_row(sheet, header, ["Autres"], start_col=other_col)
        cols.append(other_col)
        for row in months:
            sheet.cell(row=row, column=total_col, value=when(
                row, by_month(VENTES, value_label, row))).number_format = number_format
            for col in cols[1:-1]:
                criterion = '"*"&%s$%d&"*"' % (get_column_letter(col), header)
                sheet.cell(row=row, column=col, value=when(
                    row, by_month(VENTES, value_label, row, ("Catégories", criterion)))
                ).number_format = number_format
            sheet.cell(row=row, column=other_col, value=when(row, "%s%d-SUM(%s%d:%s%d)" % (
                get_column_letter(total_col), row, get_column_letter(cols[1]), row,
                get_column_letter(cols[-2]), row))).number_format = number_format
        total_row(sheet, months[-1] + 1, months[0], months[-1], cols)
        for col in cols:
            sheet.column_dimensions[get_column_letter(col)].width = 14
        return other_col

    end = block(4, "Recettes TTC (€)", "Montant TTC", MONEY)
    block(end + 2, "Poids vendu (kg)", "Poids (kg)", "#,##0.0")
    sheet.row_dimensions[header].height = 30
    sheet.cell(row=months[-1] + 3, column=1, value=(
        "« Autres » = total moins les catégories listées. Un produit rangé dans deux catégories "
        "listées est compté dans les deux.")).font = Font(italic=True)
    save(workbook, [VENTES], "statistiques_ventes.xlsx")


# -- 3. Mouvements de caisse et chèques (≈ SORTIES / FERMETURES) ---------------------------

def build_caisse():
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Résumé"
    period_header(sheet, "Mouvements de caisse et chèques")
    sheet.column_dimensions["A"].width = 38
    sheet.column_dimensions["B"].width = 16
    rows = [
        ("Espèces", None, None),
        ("Fonds de caisse à l'ouverture de la 1re session", "=INDEX(%s,2)" % ref(SESSIONS, "Fond de caisse"), MONEY),
        ("Espèces encaissées (ventes)", "=SUM(%s)" % ref(SESSIONS, "Espèces encaissées"), MONEY),
        ("Entrées de caisse", '=SUMIFS(%s,%s,"Entrée")' % (ref(MOUVEMENTS, "Montant"), ref(MOUVEMENTS, "Type")), MONEY),
        ("Sorties de caisse", '=SUMIFS(%s,%s,"Sortie")' % (ref(MOUVEMENTS, "Montant"), ref(MOUVEMENTS, "Type")), MONEY),
        ("Écarts de comptage", "=SUM(%s)" % ref(SESSIONS, "Écart de caisse"), MONEY),
        ("", None, None),
        ("Chèques", None, None),
        ("Nombre de chèques", '=COUNTIFS(%s,"Chèque*",%s,">0")' % (
            ref(PAIEMENTS, "Moyen de paiement"), ref(PAIEMENTS, "Montant")), "0"),
        ("Total des chèques", '=SUMIFS(%s,%s,"Chèque*")' % (
            ref(PAIEMENTS, "Montant"), ref(PAIEMENTS, "Moyen de paiement")), MONEY),
    ]
    for i, (label, formula, number_format) in enumerate(rows, start=5):
        cell = sheet.cell(row=i, column=1, value=label)
        if formula is None:
            cell.font = BOLD
            continue
        value = sheet.cell(row=i, column=2, value=formula)
        value.number_format = number_format
    sheet.cell(row=16, column=1, value=(
        "Détail : feuilles Chèques (liste à déposer en banque), Mouvements de caisse "
        "et Sessions (comptage de chaque fermeture).")).font = Font(italic=True)

    checks = workbook.create_sheet("Chèques")
    checks["A1"] = "Chèques reçus du"
    checks["A1"].font = TITLE
    checks["B1"] = "{{date_debut}}"
    checks["C1"] = "au"
    checks["D1"] = "{{date_fin}}"
    checks["A2"] = "Total"
    checks["A2"].font = BOLD
    checks["B2"] = '=SUMIFS(%s,%s,"Chèque*")' % (ref(PAIEMENTS, "Montant"), ref(PAIEMENTS, "Moyen de paiement"))
    checks["B2"].number_format = MONEY
    checks["B2"].font = BOLD
    checks["A4"] = "{{table:Paiements | Moyen de paiement = Chèque}}"
    save(workbook, [MOUVEMENTS, SESSIONS, PAIEMENTS], "mouvements_caisse_et_cheques.xlsx")


if __name__ == "__main__":
    build_compta()
    build_stats()
    build_caisse()
