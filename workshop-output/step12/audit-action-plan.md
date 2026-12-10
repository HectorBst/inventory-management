# Plan d'action issu des audits (étape 12, agent teams adaptées)

Périmètre : application `inventory-management`, état du fork après la fonctionnalité Restocking et la refonte de Reports. Date : 2026-12-10.

## 1. Méthode, et ce qui diffère du guide

Le guide demande une équipe d'agents qui échangent entre eux (flag agent-teams). Ce n'est pas possible dans cette session cloud : je ne peux ni activer le flag, ni faire dialoguer deux agents. J'ai adapté ainsi :

- Trois analystes en lecture seule, lancés en parallèle, chacun avec un angle unique : sécurité, performance, UX et accessibilité. Chacun a mesuré dans l'application qui tourne (Playwright, requêtes réelles), pas seulement lu le code.
- Un relecteur indépendant du backend, en contexte neuf, sans savoir qui avait écrit le code.
- Moi en synthèse : j'ai relu les rapports comme des données, revérifié dans le code les constats qui décident de l'ordre (colonne « Vérifié »), et recalibré les gravités.

Limite générale : aucun essai avec des personnes, aucun lecteur d'écran réel, Chromium seul. Les gravités UX sont des probabilités de gêne, pas des fréquences mesurées.

## 2. Ce qui est déjà corrigé

| Constat | Correction | Preuve |
|---|---|---|
| S4 : budget infini, NaN ou démesuré (500 sur `inf`, `Infinity` et `1e308` acceptés en POST, 500 sur `NaN` en POST) | Plafond 1 000 000 000 USD sur le GET et le POST, réponse 422 à corps JSON valide même si l'entrée rejetée est NaN ou infinie | Commit `4f15c05`, tests écrits d'abord (16 rouges pour la bonne raison), 117 tests verts, 18 mutants sur 18 tués |
| S5 : commandes sans borne de forme | Au plus 100 lignes par commande, SKU de 64 caractères au plus | Idem |
| S9 : ordre de la liste dépendant de l'ordre de stockage | Tri par numéro de commande | Idem |
| Relecteur backend, majeurs 2 et 3 : règle « on saute l'article inabordable » et règles R5 (numérotation, délai le plus long, calendrier UTC) non testées | Tests ajoutés, horloge injectable, compteur réinitialisé par test | Idem (mutants `break`, `lines[0]`, `lines[-1]`, horloge naïve, numéro sans zéros : tués) |
| Relecteur, mineurs 4, 5, 7, 8, 10, 11 et 12 (docstrings) | Variable `month` non écrasée, commentaire d'epsilon corrigé (19,2 // 6,4), délai absent = article non proposé, stock additionné entre entrepôts, contrat complet d'une ligne testé, renommages | Idem |
| Reports : 13 `console.log`, filtres ignorés, axios en dur, Options API, textes et `$` en dur, clés d'index, arrondi tronqué, erreur jamais effacée, O(n²), état vide absent | Refonte en Composition API, filtres globaux, i18n en/ja, montants via l'utilitaire commun | Mon contrôle indépendant : 42 vérifications sur 42 (valeurs affichées égales au JSON de l'API pour 7 combinaisons de filtres, erreur puis reprise, réponse périmée, japonais, `/backlog`) |

## 3. Plan priorisé de ce qui reste

Échelle : P1 = à traiter avant de présenter l'application à quelqu'un d'autre ; P2 = à planifier ; P3 = opportuniste. « Vérifié » : oui = j'ai relu le code ou mesuré moi-même ; rapport = repris du rapport de l'analyste, non revérifié.

### P1

| Id | Constat | Vérifié | Correction | Coût |
|---|---|---|---|---|
| U1 / F5 | Bouton « Create PO » du Dashboard sans effet : `PurchaseOrderModal` utilisé (`Dashboard.vue:289`) mais jamais importé, aucune route `/api/purchase-orders`. En plus, `/api/tasks` renvoie 404 à chaque chargement (`App.vue:94`) | oui (code et console du parcours complet) | Soit construire composant et routes, soit masquer le bouton avec une explication. Retirer l'appel `getTasks` tant que la route n'existe pas | Faible pour masquer, moyen pour construire |
| U2 | Menus Langue et Profil inutilisables au clavier : items sur `mousedown`, fermeture sur `blur` (`LanguageSwitcher.vue:6,39`, `ProfileMenu.vue:6,39,50,64`), pas d'`aria-expanded` | oui (code) | `click` au lieu de `mousedown`, fermeture seulement si le focus quitte le conteneur, Échap, attributs ARIA | Faible |
| U4 | Les 4 filtres globaux n'ont pas de nom accessible : `<label>` sans `for`, selects sans `id` (`FilterBar.vue`) ; bouton Reset nommé par un `title` anglais | oui (code) | `id` et `for`, `aria-label` traduit | Très faible |
| U5 | Une erreur de chargement reste affichée même quand l'API revient (`error` jamais remis à zéro dans Orders, Inventory, Demand, Spending, Dashboard) ; états vides muets | oui (aucune remise à zéro dans ces vues) | Remettre `error` à zéro à chaque chargement, reprendre le motif de Restocking (message traduit, `role="alert"`, bouton Réessayer) | Faible |
| U6 | Japonais : Orders et Inventory affichent `¥` sans conversion (335 470 USD affiché ¥335 470), alors que Dashboard, Reports et Restocking convertissent ; `<html lang="en">` fixe (`index.html:2`) | oui pour `lang`, rapport pour les montants | Un seul formateur de montants, `lang` mis à jour par `setLocale` | Moyen |
| U8 | Reflow : en-tête cassé entre 641 et 1243 px, 4 pages débordent à 320 px (WCAG 1.4.10) | en partie (j'ai traité l'en-tête à 1440 px et sur Restocking, pas les autres pages) | Onglets défilants ou menu, grilles en `minmax(min(100%, Npx), 1fr)` | Moyen |
| S2 | Restocking : les quantités commandées ne sont pas déduites des besoins, donc le même besoin peut être commandé plusieurs fois et le budget est déclaré par le client. Le relecteur backend pose la même question (Q1) | oui (`quantity_needed` ne dépend que de la prévision et du stock) | Décision produit : déduire les commandes en cours des besoins (changement de règle R1, tests à ajouter) ou assumer la démo et l'écrire dans la spécification | Moyen |

### P2

| Id | Constat | Vérifié | Correction |
|---|---|---|---|
| U3 | Lignes et barres cliquables sans clavier ; 6 modales sans `role="dialog"`, sans piège de focus, sans Échap | rapport | Un composant modale commun et de vrais boutons |
| U9 | « My Tasks » : ajout et suppression sans effet visible, état non réactif (`splice` sur un `computed`, `App.vue:119`) | oui (code, `splice` confirmé) | État en `ref`, message d'erreur |
| U7 | Les commandes Submitted sont à la fin d'une page de 250 lignes ; formats de date et de montant différents selon les pages | rapport | Section au-dessus ou pagination, un helper partagé |
| U10 | Restocking : pas d'annonce quand les résultats changent, pas de `aria-valuetext`, pas de confirmation avant « Place Order » | rapport | Zone `role="status"`, résumé de confirmation |
| U11 | Focus masqué par les barres collantes (WCAG 2.4.11), pas de lien d'évitement | oui (aucun `scroll-padding`) | `scroll-padding-top`, lien d'évitement, `document.title` par route |
| U12 | Contrastes sous 4,5:1 (vert, orange, bleu des boutons), donut sans alternative texte | rapport (ratios calculés par l'analyste) | Assombrir quatre couleurs, `role="img"` |
| F2 | Orders rend 250 lignes sans pagination (5 072 nœuds, environ 256 ms de thread principal) | rapport | Pagination ou virtualisation |
| F3 | `/api/orders` pèse 110 Ko sans compression ni cache, Spending le télécharge pour des totaux mensuels | rapport | Compression, ou un endpoint d'agrégats |
| F6 | `formatDate` d'Orders recrée un `Intl` et appelle `useI18n()` à chaque cellule, environ 25 à 30 % du coût de rendu | oui (`Orders.vue:240-242`) | Formateur créé une fois par langue |
| S1 | L'API écoute sur `0.0.0.0` (`main.py:509`) | oui | `127.0.0.1` en local, variable d'environnement sinon |
| S3 | CORS `*` avec `allow_credentials=True` (`main.py:55-56`), documenté comme « développement local » | oui | Origines explicites dès qu'il y a une écriture exposée |
| S6, S7 | Dépendances non figées, `npx -y` non épinglé et `@playwright/mcp@latest` dans la configuration MCP du dépôt | rapport | Épingler |
| Relecteur 9 | Logique de réapprovisionnement dans `main.py` | oui | Module `restocking.py` de fonctions pures, hors de ce lot |

### P3

F1 (réponse périmée sur Orders, Dashboard, Inventory, Demand : reproduit avec un délai artificiel de 1,5 s, latence locale de 2 à 3 ms), F4 (historique des commandes sans borne, recoupe S5 déjà borné en forme mais pas en nombre), F7, F8, F9, F10, F11, S8 (CSP, `/docs` exposé), S10 (`localStorage` non validé, `useI18n.js:11`), S11 (URL d'API en dur en http).

## 4. Recalibrage de mes analystes

- **U1 : P0 chez l'analyste UX, P1 chez moi.** La fonction est cassée avant mon intervention et ne fait pas partie du périmètre métier du réapprovisionnement. Elle reste visible, donc à traiter avant une démonstration, mais ne bloque pas l'usage des autres pages.
- **U2 : P0 chez l'analyste, P1 chez moi.** La barrière clavier est complète, mais elle touche langue, profil et tâches, pas le stock ni les commandes. L'analyste le dit lui-même parmi ses constats probablement surévalués.
- **S2 : P2 chez l'analyste sécurité, P1 chez moi pour la partie fonctionnelle.** La partie « sécurité » est faible (données en mémoire, sans enjeu financier réel), mais le défaut produit est réel et deux relectures indépendantes le soulèvent. C'est une décision de règle métier, que je ne tranche pas seul.
- **F1 et F4 : P3**, comme les analystes le suggèrent, vu la latence locale et le volume.
- **S3 : P2.** Le risque est réel dès que l'API sort d'un poste de développement, mais le code et `server/CLAUDE.md` le disent explicitement.

Recoupements : S5 et F4 (commandes sans borne), U1 et F5 (route `/api/tasks` manquante et composant absent : un seul chantier « fonctions fantômes du Dashboard »), U6 et U7 (formats et monnaie : un seul chantier « un helper partagé »).

## 5. Décisions à prendre

1. S2 : déduire les commandes déjà passées des besoins, ou assumer la démo ?
2. U1 et F5 : construire le bon de commande et les tâches, ou masquer les fonctions ?
3. Les corrections U2, U4, U5, S1, F6 sont à faible coût et sans effet visuel ; je propose un lot unique si vous le souhaitez.

## 6. Non vérifié

- Aucun essai avec des personnes ni lecteur d'écran réel.
- Les contrastes (U12) et les débordements à 320 px (U8) viennent des mesures de l'analyste UX.
- Les gains de performance chiffrés (F2, F6) sont des mesures locales sur un jeu de 250 commandes.
- Le japonais n'a pas été relu par une personne qui le lit couramment.
