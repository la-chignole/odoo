# -*- coding: utf-8 -*-
"""Build template workbooks from the table definitions -- no Odoo import.

- :func:`build_starter`: the "fichier de départ" -- a guide sheet listing
  every table and column (always in sync with the code, since it's built
  from the same definitions), an example sheet of ready-to-copy formulas,
  and one data sheet per table. Once filled it is itself a valid template.
- :func:`column_ref` / :func:`column_letter`: write formulas that point at a
  table's column by name instead of by hard-coded letter.
"""

import io

from openpyxl import Workbook

from .workbook_filler import GUIDE_SHEET
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

TITLE = Font(bold=True, size=14)
BOLD = Font(bold=True)
HEADER_FILL = PatternFill("solid", fgColor="DDEBF7")
MONEY = '#,##0.00" €"'  # space inside the quotes: see workbook_filler.NUMBER_FORMATS


def column_letter(spec, label):
    for index, column in enumerate(spec.columns, start=1):
        if column.label == label:
            return get_column_letter(index)
    raise KeyError("%s has no column %r" % (spec.title, label))


def column_ref(spec, label):
    """``'Mouvements de caisse'!K:K`` -- a whole column of a data sheet."""
    sheet = spec.title if spec.title.isalnum() else "'%s'" % spec.title
    letter = column_letter(spec, label)
    return "%s!%s:%s" % (sheet, letter, letter)


def header_row(sheet, row, labels, start_col=1):
    for offset, label in enumerate(labels):
        cell = sheet.cell(row=row, column=start_col + offset, value=label)
        cell.font = BOLD
        cell.fill = HEADER_FILL


def add_guide_sheet(workbook, specs):
    sheet = workbook.create_sheet(GUIDE_SHEET, 0)
    sheet.column_dimensions["A"].width = 16
    sheet.column_dimensions["B"].width = 26
    sheet.column_dimensions["C"].width = 90
    lines = [
        ("Comment fonctionne ce fichier", TITLE),
        ("", None),
        ("1. Une feuille qui porte le nom d'une table (ci-dessous) est remplie "
         "automatiquement par Odoo : tout ce qu'elle contient est remplacé par les "
         "données de la période choisie. N'écrivez rien dedans.", None),
        ("2. Vos calculs vont sur d'autres feuilles, avec des formules normales "
         "qui lisent ces tables, par exemple SOMME.SI.ENS (SUMIFS) — voir la "
         "feuille « Exemple ».", None),
        ("3. {{date_debut}}, {{date_fin}} et {{date_export}} dans une cellule sont "
         "remplacés par les dates de la période et la date du jour.", None),
        ("4. Pour une liste filtrée, écrivez seul dans une cellule : "
         "{{table:Paiements | Moyen de paiement = Chèque}} — la table est écrite "
         "à partir de cette cellule (rien en dessous, sinon c'est écrasé).", None),
        ("5. Enregistrez au format « Excel 2007-365 (.xlsx) », puis envoyez le "
         "fichier dans Odoo : Point de vente ▸ Rapports ▸ Modèles d'export.", None),
        ("Les colonnes gardent toujours la même lettre : vos formules restent "
         "valables d'un export à l'autre. Les graphiques et images ne sont pas "
         "conservés par la génération.", None),
    ]
    row = 1
    for text, font in lines:
        cell = sheet.cell(row=row, column=1, value=text)
        if font:
            cell.font = font
        row += 1
    for spec in specs:
        row += 1
        cell = sheet.cell(row=row, column=1, value="Table « %s »" % spec.title)
        cell.font = TITLE
        row += 1
        sheet.cell(row=row, column=1, value=spec.description).alignment = Alignment(wrap_text=False)
        row += 1
        header_row(sheet, row, ["Colonne", "Nom", "Contenu"])
        for index, column in enumerate(spec.columns, start=1):
            row += 1
            sheet.cell(row=row, column=1, value=get_column_letter(index))
            sheet.cell(row=row, column=2, value=column.label)
            sheet.cell(row=row, column=3, value=column.help)
        row += 1
    return sheet


def add_example_sheet(workbook, specs_by_key):
    ventes = specs_by_key["ventes"]
    paiements = specs_by_key["paiements"]
    mouvements = specs_by_key["mouvements_caisse"]
    sessions = specs_by_key["sessions"]
    sheet = workbook.create_sheet("Exemple", 1)
    sheet.column_dimensions["A"].width = 34
    for letter in "BCDEF":
        sheet.column_dimensions[letter].width = 16

    sheet["A1"] = "Exemples de formules"
    sheet["A1"].font = TITLE
    sheet["A2"] = "Période du"
    sheet["B2"] = "{{date_debut}}"
    sheet["C2"] = "au"
    sheet["D2"] = "{{date_fin}}"

    sheet["A4"] = "Totaux de la période"
    sheet["A4"].font = BOLD
    totals = [
        ("Total ventes TTC", "=SUM(%s)" % column_ref(ventes, "Montant TTC"), MONEY),
        ("Poids vendu (kg)", "=SUM(%s)" % column_ref(ventes, "Poids (kg)"), "0.0"),
        ("Encaissé en espèces", '=SUMIFS(%s,%s,"Espèces")' % (
            column_ref(paiements, "Montant"), column_ref(paiements, "Moyen de paiement")), MONEY),
        ("Encaissé en chèques", '=SUMIFS(%s,%s,"Chèque*")' % (
            column_ref(paiements, "Montant"), column_ref(paiements, "Moyen de paiement")), MONEY),
        ("Sorties de caisse", '=SUMIFS(%s,%s,"Sortie")' % (
            column_ref(mouvements, "Montant"), column_ref(mouvements, "Type")), MONEY),
        ("Écarts de caisse (sessions fermées)", "=SUM(%s)" % column_ref(sessions, "Écart de caisse"), MONEY),
    ]
    row = 5
    for label, formula, number_format in totals:
        sheet.cell(row=row, column=1, value=label)
        cell = sheet.cell(row=row, column=2, value=formula)
        cell.number_format = number_format
        row += 1

    row += 1
    sheet.cell(row=row, column=1, value="Ventes d'une catégorie (tapez son nom en B) :").font = BOLD
    category_row = row + 1
    sheet.cell(row=category_row, column=1, value="Catégorie")
    sheet.cell(row=category_row, column=2, value="Outilthèque")
    cell = sheet.cell(row=category_row + 1, column=1, value="Total TTC de la catégorie")
    cell = sheet.cell(row=category_row + 1, column=2, value='=SUMIFS(%s,%s,"*"&B%d&"*")' % (
        column_ref(ventes, "Montant TTC"), column_ref(ventes, "Catégories"), category_row))
    cell.number_format = MONEY
    sheet.cell(row=category_row + 2, column=1, value="Tout sauf cette catégorie")
    cell = sheet.cell(row=category_row + 2, column=2, value='=SUMIFS(%s,%s,"<>*"&B%d&"*")' % (
        column_ref(ventes, "Montant TTC"), column_ref(ventes, "Catégories"), category_row))
    cell.number_format = MONEY

    row = category_row + 4
    sheet.cell(row=row, column=1, value="Par mois (12 mois à partir de la date de début)").font = BOLD
    row += 1
    header_row(sheet, row, ["Mois", "Année", "N° mois", "Ventes TTC", "Poids (kg)"])
    for offset in range(12):
        row += 1
        sheet.cell(row=row, column=1, value="=EDATE(DATE(YEAR($B$2),MONTH($B$2),1),%d)" % offset
                   ).number_format = "MM/YYYY"
        sheet.cell(row=row, column=2, value="=YEAR(A%d)" % row)
        sheet.cell(row=row, column=3, value="=MONTH(A%d)" % row)
        sheet.cell(row=row, column=4, value="=SUMIFS(%s,%s,B%d,%s,C%d)" % (
            column_ref(ventes, "Montant TTC"), column_ref(ventes, "Année"), row,
            column_ref(ventes, "Mois"), row)).number_format = MONEY
        sheet.cell(row=row, column=5, value="=SUMIFS(%s,%s,B%d,%s,C%d)" % (
            column_ref(ventes, "Poids (kg)"), column_ref(ventes, "Année"), row,
            column_ref(ventes, "Mois"), row)).number_format = "0.0"
    return sheet


def build_starter(specs):
    """The starter template (bytes): guide, examples, one sheet per table."""
    workbook = Workbook()
    workbook.remove(workbook.active)
    add_guide_sheet(workbook, specs)
    add_example_sheet(workbook, {spec.key: spec for spec in specs})
    for spec in specs:
        workbook.create_sheet(spec.title)
    buffer = io.BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()
