# -*- coding: utf-8 -*-
"""Fill an .xlsx template with raw data tables -- no Odoo import on purpose,
so this file can be tested on its own.

The whole template "language" is three things (see doc/GUIDE.md for the
user-facing version):

1. A sheet whose *name* is a table's name (``Ventes``, ``Paiements``, ...;
   case, accents and spaces ignored) is a data sheet: everything below its
   first row is erased, then the table is written there -- headers on row 1,
   one line per record below. Any generated file is therefore itself a valid
   template: regenerating just replaces the data.
2. A cell containing exactly ``{{table:<name>}}`` (optionally followed by
   ``| <column> = <value>`` filters) writes the table *at that cell* --
   headers there, records below, overwriting whatever is in the way. Meant
   for a filtered list (e.g. only checks) on a sheet that also holds other
   things.
3. ``{{date_debut}}``, ``{{date_fin}}``, ``{{date_export}}`` anywhere in a
   cell: replaced by the period's dates (a real date when alone in the cell,
   text ``dd/mm/yyyy`` when mixed with other text).

Each filled placeholder leaves a cell comment holding its original text,
read back on the next generation -- so a generated file re-uploaded as a
template still refreshes its dates and filtered lists instead of keeping
the old ones. A sheet named ``Lisez-moi`` is never touched, so it can quote placeholders
as examples. Every calculation is left to the spreadsheet's own formulas,
which the file asks to be recalculated when opened.
"""

import datetime
import io
import re
import unicodedata
import zipfile
from collections import namedtuple

from openpyxl import load_workbook
from openpyxl.comments import Comment
from openpyxl.styles import Font
from openpyxl.utils import get_column_letter
from openpyxl.utils.exceptions import InvalidFileException

#: One column of a table: header label, value kind (drives the cell number
#: format), and a one-line description shown in the generated guide.
Column = namedtuple("Column", "label kind help")
#: A table's definition (key, sheet title, description, columns) -- the rows
#: themselves are computed separately, only for tables a template uses.
TableSpec = namedtuple("TableSpec", "key title description columns")

NUMBER_FORMATS = {
    "date": "DD/MM/YYYY",
    "datetime": "DD/MM/YYYY HH:MM",
    "time": "HH:MM",
    # The space must stay inside the quotes: LibreOffice (25.8) saves a bare
    # space before "€" as a thousands separator, i.e. "divide by 1000".
    "money": '#,##0.00" €"',
    "kg": "0.000",
    "int": "0",
    "number": "0.###",
    "text": None,
}

_PLACEHOLDER = re.compile(r"\{\{\s*(.*?)\s*\}\}")
_TABLE_MARKER = re.compile(r"^table\s*:\s*(.+)$", re.S | re.I)
_FILTER = re.compile(r"^(.+?)\s*(!=|≠|=)\s*(.*)$", re.S)
_VALUE_KEYS = ("date_debut", "date_fin", "date_export")
GUIDE_SHEET = "Lisez-moi"
#: Starts the comment left on a filled cell, followed by its template text.
_COMMENT_PREFIX = "Rempli par Odoo à partir de : "


def _sheets(workbook):
    """Every sheet the engine may read or write -- all but the guide."""
    return [s for s in workbook.worksheets if normalize(s.title) != normalize(GUIDE_SHEET)]


class TemplateError(Exception):
    """The template can't be used as given -- message meant for the user."""


def normalize(text):
    """``"Mouvements de caisse"`` -> ``"mouvementsdecaisse"``: lowercase,
    no accents, letters and digits only -- so names match however they're
    typed."""
    text = unicodedata.normalize("NFKD", str(text))
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    return re.sub(r"[^a-z0-9]", "", text.lower())


def find_spec(specs, name):
    """The TableSpec whose key or title matches ``name``, else None."""
    wanted = normalize(name)
    for spec in specs:
        if wanted in (normalize(spec.key), normalize(spec.title)):
            return spec
    return None


def open_workbook(template_bytes):
    try:
        return load_workbook(io.BytesIO(template_bytes))
    except (KeyError, zipfile.BadZipFile, InvalidFileException, OSError) as exc:
        raise TemplateError(
            "Ce fichier n'est pas un classeur .xlsx valide. Dans LibreOffice, "
            "utilisez « Enregistrer sous » et choisissez le format "
            "« Excel 2007-365 (.xlsx) » (un fichier .ods renommé ne suffit pas)."
        ) from exc


# -- reading a template -------------------------------------------------------

def _parse_filters(parts, spec, where):
    filters = []
    labels = {normalize(col.label): index for index, col in enumerate(spec.columns)}
    for part in parts:
        match = _FILTER.match(part.strip())
        if not match:
            raise TemplateError(
                "%s : filtre « %s » incompris -- écrivez par exemple "
                "« Moyen de paiement = Chèque »." % (where, part.strip())
            )
        column, operator, value = match.groups()
        if normalize(column) not in labels:
            raise TemplateError(
                "%s : la table « %s » n'a pas de colonne « %s ». Colonnes : %s."
                % (where, spec.title, column.strip(),
                   ", ".join(col.label for col in spec.columns))
            )
        values = {normalize(v) for v in value.split(",") if v.strip()}
        filters.append((labels[normalize(column)], operator == "=", values))
    return filters


def _template_text(cell):
    """The cell's template text: its value if it holds a placeholder, else
    the placeholder remembered in the comment of a previous generation."""
    if isinstance(cell.value, str) and "{{" in cell.value:
        return cell.value
    comment = cell.comment.text if cell.comment else ""
    if comment.startswith(_COMMENT_PREFIX):
        return comment[len(_COMMENT_PREFIX):].strip()
    return None


def _remember(cell, text):
    cell.comment = Comment(_COMMENT_PREFIX + text, "Odoo", width=320, height=60)


def scan(workbook, specs):
    """Everything a template asks for, validated: ``(data_sheets, markers)``
    where ``data_sheets`` is ``[(sheet, spec)]`` and ``markers`` is
    ``[(cell, spec, filters, text)]``. Raises TemplateError on the first
    problem."""
    data_sheets, markers = [], []
    for sheet in _sheets(workbook):
        spec = find_spec(specs, sheet.title)
        if spec:
            data_sheets.append((sheet, spec))
        if spec:
            continue  # erased and refilled whole: nothing to read in it
        for row in sheet.iter_rows():
            for cell in row:
                text = _template_text(cell)
                if not text:
                    continue
                where = "Feuille « %s », cellule %s" % (sheet.title, cell.coordinate)
                for token in _PLACEHOLDER.findall(text):
                    marker = _TABLE_MARKER.match(token)
                    if not marker:
                        if normalize(token) not in [normalize(k) for k in _VALUE_KEYS]:
                            raise TemplateError(
                                "%s : « {{%s}} » inconnu. Valeurs possibles : %s, ou "
                                "{{table:<nom>}}." % (
                                    where, token,
                                    ", ".join("{{%s}}" % k for k in _VALUE_KEYS)))
                        continue
                    if _PLACEHOLDER.fullmatch(text.strip()) is None:
                        raise TemplateError(
                            "%s : {{table:...}} doit être seul dans sa cellule." % where)
                    parts = marker.group(1).split("|")
                    target = find_spec(specs, parts[0])
                    if target is None:
                        raise TemplateError(
                            "%s : table « %s » inconnue. Tables : %s." % (
                                where, parts[0].strip(),
                                ", ".join(s.title for s in specs)))
                    markers.append((cell, target, _parse_filters(parts[1:], target, where), text))
    return data_sheets, markers


def used_tables(template_bytes, specs):
    """Titles of the tables a template uses (for display) -- raises
    TemplateError if the template has a problem."""
    data_sheets, markers = scan(open_workbook(template_bytes), specs)
    titles = {spec.title for _sheet, spec in data_sheets}
    titles |= {spec.title for _cell, spec, _filters, _text in markers}
    return sorted(titles)


# -- writing -----------------------------------------------------------------

def _matches(row, filters):
    for index, is_equal, values in filters:
        found = normalize(row[index] if row[index] is not None else "") in values
        if found != is_equal:
            return False
    return True


def _write_table(sheet, top, left, spec, rows):
    """Headers at (top, left), rows below; returns the last row written."""
    bold = Font(bold=True)
    for offset, column in enumerate(spec.columns):
        cell = sheet.cell(row=top, column=left + offset, value=column.label)
        cell.font = bold
    for row_offset, row in enumerate(rows, start=1):
        for offset, column in enumerate(spec.columns):
            cell = sheet.cell(row=top + row_offset, column=left + offset, value=row[offset])
            number_format = NUMBER_FORMATS.get(column.kind)
            if number_format:
                cell.number_format = number_format
    for offset, column in enumerate(spec.columns):
        letter = get_column_letter(left + offset)
        width = max(len(column.label), 10 if column.kind != "text" else 14) + 2
        if (sheet.column_dimensions[letter].width or 0) < width:
            sheet.column_dimensions[letter].width = width
    return top + len(rows)


def _format_value(value):
    if isinstance(value, (datetime.date, datetime.datetime)):
        return value.strftime("%d/%m/%Y")
    return "" if value is None else str(value)


def fill(template_bytes, specs, get_rows, values):
    """Return the filled workbook as bytes.

    :param specs: every TableSpec that exists.
    :param get_rows: ``get_rows(spec) -> list of rows`` (each row a list in
        ``spec.columns`` order) -- only called for tables the template uses.
    :param values: ``{"date_debut": date, ...}`` for the plain placeholders.
    """
    workbook = open_workbook(template_bytes)
    data_sheets, markers = scan(workbook, specs)
    cache = {}

    def rows_of(spec):
        if spec.key not in cache:
            cache[spec.key] = get_rows(spec)
        return cache[spec.key]

    for sheet, spec in data_sheets:
        if sheet.max_row > 1:
            sheet.delete_rows(2, sheet.max_row - 1)
        rows = rows_of(spec)
        last_row = _write_table(sheet, 1, 1, spec, rows)
        sheet.auto_filter.ref = "A1:%s%d" % (get_column_letter(len(spec.columns)), max(last_row, 1))
        sheet.freeze_panes = "A2"

    for cell, spec, filters, text in markers:
        sheet = cell.parent
        # Erase a previous generation's list below the marker first.
        for row in range(cell.row + 1, sheet.max_row + 1):
            for column in range(cell.column, cell.column + len(spec.columns)):
                sheet.cell(row=row, column=column).value = None
        rows = [row for row in rows_of(spec) if _matches(row, filters)]
        _write_table(sheet, cell.row, cell.column, spec, rows)
        _remember(cell, text)

    lookup = {normalize(key): value for key, value in values.items()}
    marker_cells = {(cell.parent.title, cell.coordinate) for cell, *_rest in markers}
    data_titles = {sheet.title for sheet, _spec in data_sheets}
    for sheet in _sheets(workbook):
        if sheet.title in data_titles:
            continue
        for row in sheet.iter_rows():
            for cell in row:
                text = _template_text(cell)
                if not text or (sheet.title, cell.coordinate) in marker_cells:
                    continue
                _remember(cell, text)
                whole = _PLACEHOLDER.fullmatch(text.strip())
                if whole and normalize(whole.group(1)) in lookup:
                    cell.value = lookup[normalize(whole.group(1))]
                    if isinstance(cell.value, datetime.date):
                        cell.number_format = NUMBER_FORMATS["date"]
                else:
                    cell.value = _PLACEHOLDER.sub(
                        lambda m: _format_value(lookup.get(normalize(m.group(1)), m.group(0))),
                        text)

    # Formulas have no cached result once openpyxl has saved the file:
    # ask the spreadsheet application to compute them all on opening.
    workbook.calculation.fullCalcOnLoad = True
    buffer = io.BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()
