# -*- coding: utf-8 -*-
import base64
import re

from dateutil.relativedelta import relativedelta

from odoo import fields, models
from odoo.exceptions import UserError

from ..models.data_tables import SPECS
from ..utils.starter import build_starter


def _default_date_from(wizard):
    first_of_month = fields.Date.context_today(wizard).replace(day=1)
    return first_of_month - relativedelta(months=1)


def _default_date_to(wizard):
    return fields.Date.context_today(wizard).replace(day=1) - relativedelta(days=1)


class PosSpreadsheetExportWizard(models.TransientModel):
    _name = "pos.spreadsheet.export.wizard"
    _description = "Générer un export tableur"

    template_id = fields.Many2one("pos.spreadsheet.template", string="Modèle")
    date_from = fields.Date("Du", required=True, default=_default_date_from)
    date_to = fields.Date("Au", required=True, default=_default_date_to)
    result_file = fields.Binary("Fichier", readonly=True, attachment=False)
    result_filename = fields.Char(readonly=True)

    def _download(self, content, name):
        safe_name = re.sub(r"[^\w\- ]+", "", name).strip() or "export"
        self.write({
            "result_file": base64.b64encode(content),
            "result_filename": "%s %s au %s.xlsx" % (safe_name, self.date_from, self.date_to),
        })
        return {
            "type": "ir.actions.act_url",
            "url": "/web/content/?model=%s&id=%d&field=result_file"
                   "&filename_field=result_filename&download=true" % (self._name, self.id),
            "target": "self",
        }

    def action_generate(self):
        self.ensure_one()
        if not self.template_id:
            raise UserError("Choisissez un modèle à remplir.")
        content = base64.b64decode(self.template_id.generate(self.date_from, self.date_to))
        return self._download(content, self.template_id.name)

    def action_download_starter(self):
        """A ready-to-edit template, already filled with the period's data:
        guide sheet, example formulas, one sheet per table."""
        self.ensure_one()
        content = self.env["pos.spreadsheet.template"]._fill(
            build_starter(SPECS), self.date_from, self.date_to)
        return self._download(content, "Fichier de départ")
