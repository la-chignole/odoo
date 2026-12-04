# -*- coding: utf-8 -*-
"""The raw data tables a template can use -- the only place reading Odoo.

Each table is a ``TableSpec`` (its columns, shown to template authors) plus
a ``rows_<key>(env, period)`` function returning one list per record, in
column order. Adding a column = one ``Column(...)`` line + one value in the
matching ``rows_`` function, at the same position. Add new columns at the
*end* of a table: templates point at columns by letter (``Ventes!V:V``), so
inserting one in the middle would shift every column after it and break
existing templates.

Every date is converted to the local timezone, and every table carries the
same ``Date / Année / Mois / Période`` columns so a template can group by
day, month or year with a plain SUMIFS.
"""

from collections import defaultdict
from datetime import datetime, time, timedelta

import pytz

from ..utils.workbook_filler import Column, TableSpec

_SOLD_STATES = ("paid", "done")

_PERIOD_COLUMNS = [
    Column("Date", "date", "Jour (heure locale)"),
    Column("Heure", "time", "Heure (heure locale)"),
    Column("Année", "int", "Année, ex. 2026"),
    Column("Mois", "int", "Numéro du mois, 1 à 12"),
    Column("Période", "text", "Année et mois en texte, ex. 2026-03"),
]


class Period:
    """The export's date range, both days included, in the user's timezone."""

    def __init__(self, env, date_from, date_to):
        tz_name = (env.context.get("tz") or env.user.tz
                   or env.company.partner_id.tz or "Europe/Paris")
        self.tz = pytz.timezone(tz_name)
        self.date_from = date_from
        self.date_to = date_to
        # Naive UTC bounds, for searching on Datetime fields.
        self.utc_start = self._to_utc(datetime.combine(date_from, time.min))
        self.utc_end = self._to_utc(datetime.combine(date_to + timedelta(days=1), time.min))

    def _to_utc(self, local_naive):
        return self.tz.localize(local_naive).astimezone(pytz.utc).replace(tzinfo=None)

    def local(self, utc_naive):
        """A stored (naive UTC) datetime -> naive local datetime, or None."""
        if not utc_naive:
            return None
        return pytz.utc.localize(utc_naive).astimezone(self.tz).replace(tzinfo=None)

    def columns(self, utc_naive):
        """Values for the shared Date/Heure/Année/Mois/Période columns."""
        moment = self.local(utc_naive)
        if not moment:
            return [None] * len(_PERIOD_COLUMNS)
        return [moment.date(), moment.time().replace(second=0, microsecond=0),
                moment.year, moment.month, "%04d-%02d" % (moment.year, moment.month)]


def _names(records, field="name"):
    return ", ".join(sorted(records.mapped(field)))


def _product_type(product):
    return {"service": "Service", "combo": "Combo"}.get(product.type, "Bien")


def _line_weight(line):
    """Weight in kg: the one entered at the till (``pos_weight`` module) if
    any -- it's already the whole line's weight, never multiply it -- else
    the quantity when the product is sold by a weight unit, else 0."""
    if "weight" in line._fields and line.weight:
        return line.weight
    kg = line.env.ref("uom.product_uom_kgm", raise_if_not_found=False)
    uom = line.product_uom_id
    if kg and uom and uom._has_common_reference(kg):
        return uom._compute_quantity(line.qty, kg, round=False)
    return 0.0


def _payment_label(order):
    """The order's payment method, or "Mixte (A + B)" when paid several ways
    (change given back in cash doesn't count as a second method)."""
    names = sorted(set(order.payment_ids.mapped("payment_method_id.name")))
    if len(names) <= 1:
        return names[0] if names else ""
    return "Mixte (%s)" % " + ".join(names)


def _sold_lines(env, period):
    return env["pos.order.line"].search([
        ("order_id.state", "in", _SOLD_STATES),
        ("order_id.date_order", ">=", period.utc_start),
        ("order_id.date_order", "<", period.utc_end),
    ], order="id")


# -- Ventes ---------------------------------------------------------------------

VENTES = TableSpec("ventes", "Ventes", "Une ligne par article vendu (lignes de tickets payés).",
                   _PERIOD_COLUMNS + [
    Column("Point de vente", "text", "Nom de la caisse"),
    Column("Session", "text", "Session de caisse, ex. Boutique/00042"),
    Column("Commande", "text", "Référence du ticket"),
    Column("Client", "text", "Nom du client (vide si aucun)"),
    Column("Réf. client", "text", "Référence interne du client"),
    Column("Produit", "text", "Nom du produit"),
    Column("Réf. produit", "text", "Référence interne du produit"),
    Column("Catégories", "text", "Catégories point de vente du produit, séparées par des virgules"),
    Column("Étiquettes", "text", "Étiquettes du produit, séparées par des virgules"),
    Column("Type", "text", "Bien, Service ou Combo"),
    Column("Quantité", "number", "Quantité vendue (négative pour un remboursement)"),
    Column("Unité", "text", "Unité de mesure du produit"),
    Column("Poids (kg)", "kg", "Poids saisi en caisse, ou quantité si vendu au kg, sinon 0"),
    Column("Remise (%)", "number", "Remise appliquée sur la ligne"),
    Column("Montant HT", "money", "Montant de la ligne hors taxes"),
    Column("Montant TTC", "money", "Montant de la ligne taxes comprises"),
    Column("Moyen de paiement", "text", "Moyen de paiement du ticket, « Mixte (...) » si plusieurs"),
])


def rows_ventes(env, period):
    rows = []
    for line in _sold_lines(env, period):
        order, product = line.order_id, line.product_id
        rows.append(period.columns(order.date_order) + [
            order.config_id.name or "",
            order.session_id.name or "",
            order.name or "",
            order.partner_id.name or "",
            order.partner_id.ref or "",
            line.full_product_name or product.display_name,
            product.default_code or "",
            _names(product.pos_categ_ids),
            _names(product.all_product_tag_ids),
            _product_type(product),
            line.qty,
            line.product_uom_id.name or "",
            round(_line_weight(line), 3),
            line.discount,
            line.price_subtotal,
            line.price_subtotal_incl,
            _payment_label(order),
        ])
    return rows


# -- Paiements ------------------------------------------------------------------

PAIEMENTS = TableSpec("paiements", "Paiements", "Une ligne par paiement reçu en caisse.",
                      _PERIOD_COLUMNS + [
    Column("Point de vente", "text", "Nom de la caisse"),
    Column("Session", "text", "Session de caisse"),
    Column("Commande", "text", "Référence du ticket"),
    Column("Client", "text", "Nom du client (vide si aucun)"),
    Column("Moyen de paiement", "text", "Espèces, Chèque, Carte..."),
    Column("Montant", "money", "Montant encaissé (négatif pour la monnaie rendue ou un remboursement)"),
    Column("Monnaie rendue", "text", "« Oui » si la ligne est la monnaie rendue au client"),
])


def rows_paiements(env, period):
    payments = env["pos.payment"].search([
        ("pos_order_id.state", "in", _SOLD_STATES),
        ("pos_order_id.date_order", ">=", period.utc_start),
        ("pos_order_id.date_order", "<", period.utc_end),
    ], order="id")
    return [
        period.columns(payment.pos_order_id.date_order) + [
            payment.pos_order_id.config_id.name or "",
            payment.session_id.name or "",
            payment.pos_order_id.name or "",
            payment.partner_id.name or "",
            payment.payment_method_id.name or "",
            payment.amount,
            "Oui" if payment.is_change else "Non",
        ]
        for payment in payments
    ]


# -- Ventes par paiement -------------------------------------------------------------

VENTES_PAR_PAIEMENT = TableSpec(
    "ventes_par_paiement", "Ventes par paiement",
    "Chaque article vendu, réparti entre les moyens de paiement de son ticket "
    "au prorata (un ticket payé 30 € en espèces et 10 € par carte compte 75 % "
    "de chaque article en espèces, 25 % en carte). Sert à ventiler les "
    "recettes par catégorie ET par moyen de paiement.",
    _PERIOD_COLUMNS + [
        Column("Point de vente", "text", "Nom de la caisse"),
        Column("Session", "text", "Session de caisse"),
        Column("Commande", "text", "Référence du ticket"),
        Column("Moyen de paiement", "text", "Espèces, Chèque, Carte... (« Aucun » si ticket à 0 €)"),
        Column("Produit", "text", "Nom du produit"),
        Column("Catégories", "text", "Catégories point de vente du produit"),
        Column("Étiquettes", "text", "Étiquettes du produit"),
        Column("Type", "text", "Bien, Service ou Combo"),
        Column("Part du paiement (%)", "number", "Part du ticket payée par ce moyen"),
        Column("Montant HT", "money", "Part hors taxes de la ligne payée par ce moyen"),
        Column("Montant TTC", "money", "Part taxes comprises de la ligne payée par ce moyen"),
    ])


def rows_ventes_par_paiement(env, period):
    rows = []
    shares_by_order = {}
    for line in _sold_lines(env, period):
        order, product = line.order_id, line.product_id
        if order.id not in shares_by_order:
            # Net amount per method (cash change is a negative cash payment),
            # turned into shares that always add up to exactly 100 %.
            net = defaultdict(float)
            for payment in order.payment_ids:
                net[payment.payment_method_id.name or ""] += payment.amount
            total = sum(net.values())
            shares_by_order[order.id] = (
                [(name, amount / total) for name, amount in sorted(net.items()) if amount]
                if total else [("Aucun", 1.0)]
            )
        for method, share in shares_by_order[order.id]:
            rows.append(period.columns(order.date_order) + [
                order.config_id.name or "",
                order.session_id.name or "",
                order.name or "",
                method,
                line.full_product_name or product.display_name,
                _names(product.pos_categ_ids),
                _names(product.all_product_tag_ids),
                _product_type(product),
                round(share * 100, 2),
                round(line.price_subtotal * share, 2),
                round(line.price_subtotal_incl * share, 2),
            ])
    return rows


# -- Sessions ---------------------------------------------------------------------

_SESSION_STATES = {
    "opening_control": "Ouverture",
    "opened": "Ouverte",
    "closing_control": "Fermeture en cours",
    "closed": "Fermée",
}

SESSIONS = TableSpec("sessions", "Sessions", "Une ligne par session de caisse ouverte dans la période.",
                     _PERIOD_COLUMNS + [
    Column("Point de vente", "text", "Nom de la caisse"),
    Column("Session", "text", "Référence de la session"),
    Column("Responsable", "text", "Utilisateur ayant ouvert la session"),
    Column("État", "text", "Ouverte, Fermée..."),
    Column("Fermeture", "datetime", "Date et heure de fermeture (vide si encore ouverte)"),
    Column("Nombre de tickets", "int", "Tickets payés dans la session"),
    Column("Total ventes TTC", "money", "Total des tickets payés"),
    Column("Fond de caisse", "money", "Espèces dans la caisse à l'ouverture"),
    Column("Espèces encaissées", "money", "Paiements en espèces (monnaie rendue déduite)"),
    Column("Entrées de caisse", "money", "Total des entrées d'espèces manuelles"),
    Column("Sorties de caisse", "money", "Total des sorties d'espèces manuelles (nombre négatif)"),
    Column("Espèces théoriques", "money", "Ce qui devrait être en caisse à la fermeture"),
    Column("Espèces comptées", "money", "Ce qui a été compté à la fermeture"),
    Column("Écart de caisse", "money", "Comptées moins théoriques (négatif = il manque de l'argent)"),
    Column("Notes de fermeture", "text", "Commentaire saisi à la fermeture"),
])


def rows_sessions(env, period):
    rows = []
    for session in _sessions(env, period):
        orders = session.order_ids.filtered(lambda o: o.state in _SOLD_STATES)
        cash_methods = session.payment_method_ids.filtered("is_cash_count")
        cash_payments = sum(orders.payment_ids.filtered(
            lambda p: p.payment_method_id in cash_methods).mapped("amount"))
        moves = [amount for _line, amount, _reason in _cash_moves(session)]
        stop = period.local(session.stop_at)
        rows.append(period.columns(session.start_at) + [
            session.config_id.name or "",
            session.name or "",
            session.user_id.name or "",
            _SESSION_STATES.get(session.state, session.state),
            stop,
            len(orders),
            sum(orders.mapped("amount_total")),
            session.cash_register_balance_start,
            cash_payments,
            sum(amount for amount in moves if amount > 0),
            sum(amount for amount in moves if amount < 0),
            session.cash_register_balance_end,
            session.cash_register_balance_end_real if session.state == "closed" else None,
            session.cash_register_difference if session.state == "closed" else None,
            session.closing_notes or "",
        ])
    return rows


# -- Mouvements de caisse ---------------------------------------------------------------

def _cash_moves(session):
    """``[(statement line, amount, reason)]`` for a session's manual cash
    in/out operations. A session's cash lines also hold what closing adds
    (cash sales total, counting difference); the manual ones are recognised
    by their label, which the PoS always writes as
    ``<session>-<in|out (translated)>-<reason>``."""
    prefix = "%s-" % session.name
    moves = []
    for line in session.sudo().statement_line_ids.sorted(lambda l: (l.date, l.id)):
        label = line.payment_ref or ""
        if not label.startswith(prefix):
            continue
        reason = label[len(prefix):].split("-", 1)
        moves.append((line, line.amount, reason[1] if len(reason) > 1 else reason[0]))
    return moves


MOUVEMENTS_CAISSE = TableSpec(
    "mouvements_caisse", "Mouvements de caisse",
    "Une ligne par entrée ou sortie d'espèces faite depuis la caisse "
    "(bouton « Entrée/Sortie d'espèces »), pour les sessions ouvertes dans "
    "la période -- les mêmes que la table Sessions.",
    _PERIOD_COLUMNS + [
        Column("Point de vente", "text", "Nom de la caisse"),
        Column("Session", "text", "Session de caisse"),
        Column("Type", "text", "Entrée ou Sortie"),
        Column("Motif", "text", "Raison saisie en caisse"),
        Column("Montant", "money", "Montant (négatif pour une sortie)"),
        Column("Par", "text", "Personne ayant fait l'opération"),
    ])


def _sessions(env, period):
    """Sessions *opened* in the period -- shared by the Sessions and
    Mouvements de caisse tables so their totals always reconcile."""
    return env["pos.session"].search([
        ("start_at", ">=", period.utc_start),
        ("start_at", "<", period.utc_end),
    ], order="start_at, id")


def rows_mouvements_caisse(env, period):
    rows = []
    for session in _sessions(env, period):
        for line, amount, reason in _cash_moves(session):
            rows.append(period.columns(line.create_date) + [
                session.config_id.name or "",
                session.name or "",
                "Entrée" if amount > 0 else "Sortie",
                reason,
                amount,
                line.partner_id.name or line.create_uid.name or "",
            ])
    return rows


#: Every table, in the order they're listed to users.
TABLES = [
    (VENTES, rows_ventes),
    (PAIEMENTS, rows_paiements),
    (VENTES_PAR_PAIEMENT, rows_ventes_par_paiement),
    (SESSIONS, rows_sessions),
    (MOUVEMENTS_CAISSE, rows_mouvements_caisse),
]
SPECS = [spec for spec, _rows in TABLES]
ROWS_BY_KEY = {spec.key: rows for spec, rows in TABLES}
