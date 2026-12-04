# -*- coding: utf-8 -*-
"""Run with: odoo -d <db> --test-enable --test-tags /pos_spreadsheet_reports
--stop-after-init (needs the point_of_sale demo data: its main shop)."""
import base64
import io
from datetime import date, datetime

from openpyxl import load_workbook

from odoo.tests import TransactionCase, tagged

from ..models.data_tables import ROWS_BY_KEY, SPECS, Period
from ..utils.starter import build_starter


def utc(text):
    return datetime.strptime(text, "%Y-%m-%d %H:%M")


@tagged("post_install", "-at_install")
class TestPosSpreadsheetReports(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env = cls.env(context=dict(cls.env.context, tz="Europe/Paris"))
        cls.config = cls.env.ref("point_of_sale.pos_config_main", raise_if_not_found=False)
        if not cls.config:
            cls.skipTest(cls, "needs point_of_sale demo data")
        methods = cls.config.payment_method_ids
        cls.cash = methods.filtered("is_cash_count")[:1]
        cls.card = (methods - cls.cash)[:1]
        bank = cls.env["account.journal"].search([
            ("type", "=", "bank"), ("company_id", "=", cls.config.company_id.id)], limit=1)
        cls.cheque = cls.env["pos.payment.method"].create({"name": "Chèque test", "journal_id": bank.id})
        cls.config.payment_method_ids = [(4, cls.cheque.id)]

        Category = cls.env["pos.category"]
        cls.adhesion = Category.create({"name": "Adhésion test"})
        cls.bois = Category.create({"name": "Bois test"})
        kg = cls.env.ref("uom.product_uom_kgm")
        cls.p_adh = cls._product("Adhésion", 8.0, cls.adhesion, type="service")
        cls.p_bois = cls._product("Planche", 2.0, cls.bois, type="consu", uom_id=kg.id)

        cls.session = cls.env["pos.session"].create({"config_id": cls.config.id, "user_id": cls.env.uid})
        cls.session.set_opening_control(100.0, "")
        cls.session.start_at = utc("2026-08-28 07:00")
        # 7 kg of wood + a membership paid by card.
        cls._order("2026-08-28 08:00", [(cls.p_adh, 1), (cls.p_bois, 7.0)], [(cls.card, 22.0)])
        # 15 € paid 10 by cheque + 5 cash.
        cls._order("2026-08-28 09:00", [(cls.p_bois, 3.5), (cls.p_adh, 1)],
                   [(cls.cheque, 10.0), (cls.cash, 5.0)])
        # 22:30 UTC on Aug 31st = Sept 1st 00:30 in Paris.
        cls._order("2026-08-31 22:30", [(cls.p_adh, 1)], [(cls.cash, 10.0), (cls.cash, -2.0)])
        cls.session.try_cash_in_out("out", 50.0, "Dépôt banque", False,
                                    {"translatedType": "out", "formattedAmount": "50"})
        cls.period = Period(cls.env, date(2026, 8, 1), date(2026, 9, 30))

    @classmethod
    def _product(cls, name, price, category, **values):
        return cls.env["product.product"].create(dict(
            name=name, list_price=price, available_in_pos=True,
            pos_categ_ids=[(6, 0, category.ids)], taxes_id=[(5,)], **values))

    @classmethod
    def _order(cls, when, lines, payments):
        total = sum(qty * product.lst_price for product, qty in lines)
        order = cls.env["pos.order"].create({
            "session_id": cls.session.id, "date_order": utc(when),
            "amount_tax": 0, "amount_total": total, "amount_paid": 0, "amount_return": 0,
            "lines": [(0, 0, {
                "product_id": product.id, "qty": qty, "price_unit": product.lst_price,
                "price_subtotal": qty * product.lst_price,
                "price_subtotal_incl": qty * product.lst_price,
                "full_product_name": product.name,
            }) for product, qty in lines],
        })
        for method, amount in payments:
            order.add_payment({"pos_order_id": order.id, "payment_method_id": method.id,
                               "amount": amount, "is_change": amount < 0})
        order.action_pos_order_paid()
        return order

    def _rows(self, key):
        spec = next(s for s in SPECS if s.key == key)
        labels = [c.label for c in spec.columns]
        rows = [dict(zip(labels, row)) for row in ROWS_BY_KEY[key](self.env, self.period)]
        return [r for r in rows if r["Session"] == self.session.name]

    def test_ventes(self):
        rows = self._rows("ventes")
        self.assertEqual(len(rows), 5)
        self.assertAlmostEqual(sum(r["Montant TTC"] for r in rows), 22 + 15 + 8)
        self.assertAlmostEqual(sum(r["Poids (kg)"] for r in rows), 10.5)  # sold by kg
        last = rows[-1]
        self.assertEqual((last["Date"], last["Mois"], last["Période"]), (date(2026, 9, 1), 9, "2026-09"))
        self.assertTrue(rows[2]["Moyen de paiement"].startswith("Mixte"))

    def test_ventes_par_paiement_split(self):
        rows = [r for r in self._rows("ventes_par_paiement") if r["Moyen de paiement"] == self.cheque.name]
        self.assertAlmostEqual(sum(r["Montant TTC"] for r in rows), 10.0, places=1)
        cash_rows = [r for r in self._rows("ventes_par_paiement") if r["Moyen de paiement"] == self.cash.name]
        self.assertAlmostEqual(sum(r["Montant TTC"] for r in cash_rows), 5.0 + 8.0, places=1)

    def test_paiements_and_cash_moves(self):
        payments = self._rows("paiements")
        cash = sum(r["Montant"] for r in payments if r["Moyen de paiement"] == self.cash.name)
        self.assertAlmostEqual(cash, 13.0)  # change given back deducted
        moves = self._rows("mouvements_caisse")
        self.assertEqual([(m["Type"], m["Motif"], m["Montant"]) for m in moves],
                         [("Sortie", "Dépôt banque", -50.0)])
        session = self._rows("sessions")[0]
        self.assertAlmostEqual(session["Espèces encaissées"], 13.0)
        self.assertAlmostEqual(session["Sorties de caisse"], -50.0)

    def test_builtin_templates_generate(self):
        for template in self.env["pos.spreadsheet.template"].search([]):
            self.assertFalse(template.tables_used.startswith("⚠"), template.name)
            content = base64.b64decode(template.generate("2026-08-01", "2026-09-30"))
            workbook = load_workbook(io.BytesIO(content))
            self.assertTrue(workbook.calculation.fullCalcOnLoad)

    def test_starter_is_a_template(self):
        Template = self.env["pos.spreadsheet.template"]
        filled = Template._fill(build_starter(SPECS), "2026-08-01", "2026-09-30")
        ventes = load_workbook(io.BytesIO(filled))["Ventes"]
        self.assertEqual(ventes["A1"].value, "Date")
        # The generated file, uploaded as-is, is a valid template again.
        template = Template.create({"name": "Round trip", "xlsx_file": base64.b64encode(filled)})
        self.assertIn("Ventes", template.tables_used)
        refilled = load_workbook(io.BytesIO(Template._fill(filled, "2027-01-01", "2027-01-31")))
        self.assertEqual(refilled["Exemple"]["B2"].value.date(), date(2027, 1, 1))

    def test_bad_template_reports_problem(self):
        workbook = load_workbook(io.BytesIO(build_starter(SPECS)))
        workbook["Exemple"]["A1"] = "{{table:Inconnue}}"
        buffer = io.BytesIO()
        workbook.save(buffer)
        template = self.env["pos.spreadsheet.template"].create({
            "name": "Bad", "xlsx_file": base64.b64encode(buffer.getvalue())})
        self.assertTrue(template.tables_used.startswith("⚠"))
        self.assertIn("Inconnue", template.tables_used)
