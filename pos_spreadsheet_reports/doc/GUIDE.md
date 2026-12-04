# Créer un rapport tableur — guide

Un rapport est un simple fichier de tableur (LibreOffice Calc ou Excel).
Odoo y écrit les données brutes de la caisse, **vos formules font les calculs**.

## En 5 minutes

1. Dans Odoo : **Point de vente ▸ Rapports ▸ Exports tableur**, choisissez
   une période, cliquez **« Télécharger un fichier de départ »**.
2. Ouvrez le fichier. Il contient :
   - **Lisez-moi** : la liste de toutes les tables et de leurs colonnes ;
   - **Exemple** : des formules prêtes à copier ;
   - une feuille par table (**Ventes**, **Paiements**, **Ventes par paiement**,
     **Sessions**, **Mouvements de caisse**), déjà remplie avec la période.
3. Faites votre rapport sur une nouvelle feuille, avec des formules qui lisent
   ces tables. Supprimez les feuilles de tables dont vous n'avez pas besoin.
4. **Fichier ▸ Enregistrer sous**, format **« Excel 2007-365 (.xlsx) »**.
5. Dans Odoo : **Point de vente ▸ Rapports ▸ Modèles d'export ▸ Nouveau**,
   donnez un nom, déposez le fichier. La ligne « Tables utilisées » doit lister
   vos tables (sinon elle affiche le problème, précédé de ⚠).

C'est tout : **Générer** remplit le modèle pour n'importe quelle période.

## Les 3 règles

**1. Une feuille qui porte le nom d'une table est remplie par Odoo.**
Son contenu est entièrement remplacé à chaque génération : n'y écrivez rien.
Le nom est reconnu sans tenir compte des majuscules, accents et espaces
(« mouvements de caisse » marche aussi).

**2. `{{date_debut}}`, `{{date_fin}}`, `{{date_export}}`** dans une cellule
sont remplacés par le début et la fin de la période, et la date du jour.
Seuls dans leur cellule, ce sont de vraies dates (utilisables dans les
formules, par ex. `=ANNEE(B2)`).

**3. Pour une liste filtrée**, écrivez **seul dans une cellule** :

    {{table:Paiements | Moyen de paiement = Chèque}}

La table est écrite à partir de cette cellule (en-têtes puis une ligne par
enregistrement) — ne mettez rien en dessous, ce serait écrasé. Plusieurs
filtres : `| Moyen de paiement = Chèque | Point de vente = Boutique`.
Plusieurs valeurs : `= Chèque, Espèces`. Exclure : `!=` (ex.
`| Type != Service`). Majuscules et accents ne comptent pas, mais la valeur
doit être complète (`Chèque`, pas `Chè`).

## Les formules utiles

Les colonnes gardent toujours la même lettre (voir **Lisez-moi**), donc on
peut viser une colonne entière : `Ventes!U:U` = colonne « Montant TTC ».

| Pour avoir… | Formule (LibreOffice en français) |
|---|---|
| un total | `=SOMME(Ventes!U:U)` |
| un total avec conditions | `=SOMME.SI.ENS(Ventes!U:U; Ventes!M:M; "Bois")` |
| une catégorie *contenue* dans la liste | `=SOMME.SI.ENS(Ventes!U:U; Ventes!M:M; "*Bois*")` |
| tout **sauf** une catégorie | `=SOMME.SI.ENS(Ventes!U:U; Ventes!M:M; "<>*Bois*")` |
| un mois précis | `=SOMME.SI.ENS(Ventes!U:U; Ventes!C:C; 2026; Ventes!D:D; 3)` |
| un nombre de lignes | `=NB.SI.ENS(Paiements!J:J; "Chèque")` |
| une valeur tapée dans une cellule | `=SOMME.SI.ENS(Ventes!U:U; Ventes!M:M; "*"&B2&"*")` |

Excel en anglais : `SUM`, `SUMIFS`, `COUNTIFS`, `YEAR`, séparateur `,`.
Le fichier enregistré marche dans les deux, quelle que soit la langue.

**Astuce** : mettez les noms qui peuvent changer (catégorie, moyen de
paiement) dans une cellule, et faites-y référence (`"*"&B2&"*"`) plutôt que
de les écrire dans la formule : le rapport se modifie alors sans toucher aux
formules.

**Par mois** : chaque table a les colonnes `Année`, `Mois` (1 à 12) et
`Période` (texte `2026-03`). La feuille Exemple montre un tableau de 12 mois
calculés à partir de `{{date_debut}}`.

## Les tables

Liste complète des colonnes : feuille **Lisez-moi** du fichier de départ.

- **Ventes** — une ligne par article vendu : date, ticket, client, produit,
  catégories, étiquettes, type (Bien/Service), quantité, **poids (kg)**,
  montants HT/TTC, moyen de paiement (« Mixte (...) » si plusieurs).
- **Paiements** — une ligne par paiement : moyen de paiement, montant. La
  monnaie rendue est une ligne négative (« Monnaie rendue » = Oui), donc
  `SOMME` des espèces = espèces réellement gardées.
- **Ventes par paiement** — comme Ventes, mais chaque article est réparti
  entre les moyens de paiement de son ticket (un ticket payé 30 € en espèces
  et 10 € en carte compte 75 % de chaque article en espèces). Sert à ventiler
  les recettes par catégorie **et** par moyen de paiement (export comptable).
- **Sessions** — une ligne par session de caisse ouverte dans la période :
  fond de caisse, espèces encaissées, entrées/sorties, espèces théoriques et
  comptées, **écart de caisse**.
- **Mouvements de caisse** — une ligne par entrée/sortie d'espèces faite en
  caisse (dépôt en banque, achat...), avec le motif saisi, pour les mêmes
  sessions que la table Sessions.

À savoir :
- Dates et heures en heure locale ; la période inclut le dernier jour.
- Ventes et paiements : tickets payés de la période. Sessions et mouvements :
  sessions **ouvertes** dans la période.
- Un produit dans plusieurs catégories les a toutes dans « Catégories »,
  séparées par des virgules — d'où l'intérêt de `"*Bois*"`.

## Modèles fournis

- **Synthèse comptable mensuelle** — par mois et par moyen de paiement :
  encaissé réel, recettes adhésions/services/produits, écart, sorties de
  caisse. Pour le comptable.
- **Statistiques des ventes** — par mois : recettes et poids, au total et
  par catégorie (noms de catégories modifiables, en bleu).
- **Mouvements de caisse et chèques** — résumé des espèces, liste des
  chèques à déposer, détail des sessions et mouvements. Pour vérifier un
  dépôt en banque.

Pour en adapter un : ouvrez-le (bouton de téléchargement du fichier dans le
modèle), modifiez, enregistrez **sous un autre nom** et déposez-le comme
nouveau modèle — les modèles fournis sont réinitialisés à chaque mise à jour
du module.

## Limites

- Les **graphiques et images** du modèle ne sont pas conservés par la
  génération (les mises en forme, formules, filtres, mises en forme
  conditionnelles le sont). Faites le graphique après ouverture, ou utilisez
  des barres de données (mise en forme conditionnelle).
- Les formules sont calculées **à l'ouverture** du fichier par le tableur ;
  une visionneuse qui ne calcule pas (certains aperçus sur téléphone)
  afficherait des cellules vides.
- Un fichier **.ods** n'est pas accepté : enregistrez en .xlsx.
