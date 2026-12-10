# Restocking: fiche d'écran (étape 6, option A)

Niveau : nouvelle vue + une section ajoutée à une vue existante, dans une application de démonstration. Fiche concise, jetons du projet (`CLAUDE.md` : ardoise #0f172a / #64748b / #e2e8f0, statuts vert/bleu/jaune/rouge, graphiques SVG et CSS Grid, aucun emoji). Cible de conception : WCAG 2.2 AA, à vérifier dans le produit (non conforme tant qu'il n'est pas audité).

Hypothèses [hypothèse] à confirmer par la personne qui valide :
- H1 : l'onglet est placé après « Demand Forecast ». 
- H2 : la barre de filtres globale n'agit pas sur cet écran, comme pour Demand (l'API des prévisions n'a pas de filtre).
- H3 : la section « Submitted Orders » n'est pas filtrée par la barre de filtres (une commande de réapprovisionnement n'a ni entrepôt ni catégorie).
- H4 : le plafond du curseur est le budget qui finance tous les besoins (`max_budget` de l'API), pas une valeur fixe.

## EC1 Restocking (route `/restocking`)

1. **But, action principale** : fixer un budget et passer commande des articles recommandés. Action principale unique : « Place Order ».
2. **Contenus, par importance** :
   1. Budget : curseur (`input type=range`, 0 à `max_budget`, pas de 50) et champ numérique synchronisés, avec libellé visible « Budget (USD) » ; bornes affichées.
   2. Trois chiffres : Budget, Planned spend (`total_cost`), Remaining (`remaining_budget`).
   3. Tableau des lignes recommandées (vrai `table`, `caption`) : SKU, Item, Trend (texte « Rising » / « Stable », pas seulement une couleur), Demand now -> forecast, In stock, Quantity, Unit cost, Line total, Lead time (days).
   4. Pied : total, délai le plus long (jours) et date de livraison estimée (aujourd'hui + délai le plus long).
   5. Bouton Place Order.
   Données : `GET /api/restocking/recommendations?budget=` à chaque changement de budget (attente de 250 ms après le dernier geste ; une réponse périmée est ignorée). `max_budget` vient de la même réponse.
3. **États** :
   - Chargement initial : « Loading recommendations... » (`aria-busy` sur la région), contrôles inactifs.
   - Budget à 0 ou trop bas pour une unité : « No item fits this budget. Increase the budget to see recommendations. » Place Order inactif, raison lisible à côté.
   - Erreur de chargement : « Could not load recommendations. Check that the API is running, then try again. » + bouton « Retry » ; le budget saisi est conservé.
   - Envoi en cours : bouton inactif, « Placing order... ».
   - Erreur d'envoi (400 du serveur) : texte d'erreur du serveur dans une zone `role="alert"`, lignes et budget conservés, bouton réactivé.
   - Réussite : « Order RST-0001 submitted. Expected delivery 24 Dec 2026 (14 days). » (valeurs réelles) + lien « View in Orders » vers `/orders`. Zone `role="status"` ; le focus y est placé ; le budget et le tableau se réinitialisent sur une nouvelle recommandation.
4. **Textes** : tous via `t()` ; clés ajoutées à `en.js` et `ja.js`. Montants : utilitaire de devise du projet (`utils/currency.js`).
5. **Clavier et focus** : ordre Tab : curseur, champ numérique, (région défilante du tableau si elle déborde), Place Order. Flèches sur le curseur. Après envoi réussi, le focus va au message de réussite ; après une erreur d'envoi, à la zone d'erreur.
6. **Petit écran (320 px)** : les trois chiffres passent en colonne ; le tableau défile horizontalement dans une région `tabindex="0"` avec `aria-label` ; le bouton passe en pleine largeur ; cibles tactiles d'au moins 44 px.
7. **Composants et jetons** : cartes et boutons existants des autres vues (lire Dashboard, Demand et Orders pour les classes et les espacements) ; aucune valeur de couleur nouvelle hors des jetons du projet.
8. **Critères d'acceptation** :
   - EC1.1 Étant donné `max_budget` = 59 378,20, quand la page s'ouvre, alors le curseur va de 0 à 59 378,20 et affiche 0.
   - EC1.2 Quand le budget passe à 500, alors le tableau montre WDG-001 x 11 et GSK-203 x 5, dépense 499,50, reste 0,50.
   - EC1.3 Quand le budget est 0, alors « No item fits this budget » s'affiche et Place Order est inactif.
   - EC1.4 Quand l'API est arrêtée, alors le message d'erreur et « Retry » s'affichent et le budget saisi est conservé.
   - EC1.5 Quand Place Order réussit, alors le message de réussite reçoit le focus et donne le numéro de commande et la date de livraison estimée.
   - EC1.6 Au clavier seul, le budget se règle et la commande se passe sans souris.
   - EC1.7 À 320 px, aucun défilement horizontal de la page (seul le tableau défile) et le bouton reste atteignable.
   - EC1.8 Langue japonaise : aucun texte anglais en dur sur l'écran.

## EC2 Section « Submitted Orders » dans Orders (route `/orders`)

1. **But** : retrouver les commandes de réapprovisionnement passées et leur délai de livraison. Pas d'action principale (lecture).
2. **Contenus** : section sous la liste des commandes existante, titre « Submitted Orders » ; par commande (plus récente d'abord) : numéro (RST-0001), date d'envoi, nombre d'articles et d'unités, total, statut « Submitted » (texte + pastille), **Delivery lead time** en jours et date de livraison estimée. Données : `GET /api/restocking/orders`, rechargé à l'ouverture de la page.
3. **États** :
   - Vide : « No restocking orders yet. Place one from the Restocking tab. » + lien vers `/restocking`.
   - Chargement : « Loading submitted orders... ».
   - Erreur : « Could not load submitted orders. » + « Retry » ; le reste de la page Orders reste utilisable.
4. **Textes** : via `t()`, `en.js` et `ja.js`.
5. **Clavier** : éléments natifs ; liens et boutons dans l'ordre visuel.
6. **Petit écran** : une carte par commande, empilée, sans tableau large.
7. **Jetons** : ceux de la page Orders.
8. **Critères** :
   - EC2.1 Étant donné une commande envoyée avec un délai de 14 jours, quand on ouvre Orders, alors la section l'affiche avec « 14 days » et sa date de livraison estimée.
   - EC2.2 Étant donné deux commandes, alors la plus récente est en premier.
   - EC2.3 Étant donné aucune commande, alors le message vide et le lien s'affichent.
   - EC2.4 Quand les filtres globaux changent, la section ne change pas (H3).

## Évaluation

Hypothèse de conception, non éprouvée. À vérifier avec quelques personnes des rôles visés (responsable d'approvisionnement) sur la tâche « passer une commande sous 5 000 $ » : réussite sans aide, erreurs de budget, temps jusqu'à la commande.
