# pos_spreadsheet_reports

Reports without code: Odoo writes **raw data tables** into an `.xlsx`
template, and every calculation is done by the template's own spreadsheet
formulas (SUMIFS...). A new report is a new file uploaded through the UI,
not a code change. User guide (French, for template authors): `doc/GUIDE.md`.

Independent of `exports_materiautheque`; meant to replace it.

## Template language (the whole of it)

| In the template | Effect |
|---|---|
| a sheet **named** like a table (`Ventes`, `Mouvements de caisse`...) | erased and filled with that table (headers row 1) |
| `{{table:Paiements \| Moyen de paiement = Chèque}}` alone in a cell | (filtered) table written from that cell |
| `{{date_debut}}` `{{date_fin}}` `{{date_export}}` | period dates / today |
| sheet `Lisez-moi` | never touched |

Each filled placeholder leaves a cell comment holding its template text, read
back on the next generation, so a generated file is itself a valid template.

## Layout

- `models/data_tables.py`: **the only file reading Odoo.** The tables
  (`TableSpec` = columns + help) and one `rows_<key>()` function each.
  Shared `Date/Heure/Année/Mois/Période` columns, local timezone, period =
  both days inclusive. **Add columns at the end of a table only**: templates
  address columns by letter.
- `utils/workbook_filler.py`: the engine (openpyxl, no Odoo import).
- `utils/starter.py`: builds the "fichier de départ" (guide sheet generated
  from the table specs, example formulas, one sheet per table).
- `models/pos_spreadsheet_template.py`: stored templates; `generate(date_from,
  date_to)` returns base64 and is XML-RPC callable.
- `wizards/`: "Exports tableur" dialog: generate a template, or download the
  starter file.
- `data/templates/*.xlsx`: example templates, **generated** by
  `tools/build_example_templates.py` (re-run after changing table columns,
  needs `openpyxl` + `pytz`), loaded by `data/pos_spreadsheet_templates.xml`
  (overwritten on module update).

## Business rules worth knowing

- Sales/payments: orders in state `paid`/`done` whose `date_order` is in the
  period. Sessions and cash moves: sessions **opened** in the period (so the
  two tables reconcile).
- Cash moves = a session's statement lines whose label starts with
  `<session name>-` (what `pos.session.try_cash_in_out` writes); closing
  lines (cash total, counting difference) are excluded.
- Weight: `pos_weight`'s `weight` field when set (whole-line weight), else the
  quantity converted to kg when the product's unit is a weight unit, else 0.
- "Ventes par paiement" splits each line across its order's payment methods
  by net amount per method (change deducted); shares always sum to 100 %.

## Tests

```
odoo -d <db with point_of_sale demo data> -i pos_spreadsheet_reports \
     --test-enable --test-tags /pos_spreadsheet_reports --stop-after-init
```

Known limits: openpyxl drops charts and images from templates; formulas are
computed by the spreadsheet app on opening (`fullCalcOnLoad`), not by Odoo.
