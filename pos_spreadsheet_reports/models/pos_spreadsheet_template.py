# -*- coding: utf-8 -*-
import base64
import binascii

from odoo import api, fields, models
from odoo.exceptions import UserError

from ..utils import workbook_filler
from .data_tables import ROWS_BY_KEY, SPECS, Period


class PosSpreadsheetTemplate(models.Model):
    _name = "pos.spreadsheet.template"
    _description = "Modèle d'export tableur"
    _order = "sequence, name"

    name = fields.Char("Nom", required=True)
    sequence = fields.Integer(default=10)
    active = fields.Boolean(default=True)
    description = fields.Text("Description")
    xlsx_file = fields.Binary("Fichier modèle (.xlsx)", required=True, attachment=True)
    xlsx_filename = fields.Char("Nom du fichier")
    tables_used = fields.Char(
        "Tables utilisées", compute="_compute_tables_used",
        help="Tables que ce modèle fait remplir par Odoo -- ou le problème "
             "trouvé dans le fichier, précédé de ⚠.")

    @api.depends("xlsx_file")
    def _compute_tables_used(self):
        for template in self:
            if not template.xlsx_file:
                template.tables_used = ""
                continue
            try:
                titles = workbook_filler.used_tables(base64.b64decode(template.xlsx_file), SPECS)
                template.tables_used = ", ".join(titles) or "Aucune"
            except (workbook_filler.TemplateError, binascii.Error) as exc:
                template.tables_used = "⚠ %s" % exc

    # -- generation ----------------------------------------------------------

    @api.model
    def _fill(self, template_bytes, date_from, date_to):
        """Fill any template bytes for the period -> filled .xlsx bytes."""
        date_from = fields.Date.to_date(date_from)
        date_to = fields.Date.to_date(date_to)
        if not date_from or not date_to or date_from > date_to:
            raise UserError("Choisissez une période valide (date de début avant la date de fin).")
        period = Period(self.env, date_from, date_to)
        values = {
            "date_debut": date_from,
            "date_fin": date_to,
            "date_export": fields.Date.context_today(self),
        }
        try:
            return workbook_filler.fill(
                template_bytes, SPECS,
                lambda spec: ROWS_BY_KEY[spec.key](self.env, period),
                values)
        except workbook_filler.TemplateError as exc:
            raise UserError(str(exc)) from exc

    def generate(self, date_from, date_to):
        """This template filled for the period, base64-encoded -- also
        callable over XML-RPC: ``generate([id], "2026-01-01", "2026-12-31")``."""
        self.ensure_one()
        try:
            content = base64.b64decode(self.xlsx_file or b"")
        except binascii.Error as exc:
            raise UserError("Le fichier de ce modèle est illisible.") from exc
        return base64.b64encode(self._fill(content, date_from, date_to))

    def action_open_export_wizard(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": "Générer un export",
            "res_model": "pos.spreadsheet.export.wizard",
            "view_mode": "form",
            "target": "new",
            "context": {"default_template_id": self.id},
        }
