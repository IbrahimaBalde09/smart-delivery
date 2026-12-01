# Smart Delivery

Plateforme d'**optimisation de tournées de livraison** : à partir des commandes du jour, de la flotte et des dépôts, elle calcule des tournées réalisables et économiques, mesure le gain face à une planification manuelle, estime le risque de retard et anticipe la demande des prochains jours.

Django · Google OR-Tools · OSRM (OpenStreetMap) · scikit-learn · Leaflet · Chart.js · Django REST Framework

---

## Fonctionnalités

### Optimisation des tournées (CVRPTW)
Solveur **OR-Tools** (`apps/routing/solver.py`), indépendant de Django et testé :

| Contrainte | Détail |
|---|---|
| Capacités | poids **et** volume par véhicule, nombre maximal d'arrêts |
| Créneaux | fenêtres de livraison client (contraintes dures), attente autorisée |
| Horaires | service chauffeur (début / fin) et ouverture du dépôt |
| Flotte hétérogène | coût au km, coût fixe journalier, CO₂ par véhicule |
| Robustesse | une commande impossible est **écartée avec une raison** au lieu de faire échouer tout le plan |

Trois objectifs : **coût total** (km + temps chauffeur + coût fixe), **distance**, **équilibrage** des journées.
Recherche : insertion parallèle la moins chère, puis *Guided Local Search* dans le temps imparti.

- **Distances routières réelles** via OSRM (matrice et tracés), avec cache et repli automatique sur une estimation « vol d'oiseau × facteur de détour ».
- **Référence « planification manuelle »** : heuristique du plus proche voisin qui respecte capacités et créneaux. Le gain affiché (km, €) est mesuré contre elle, sur les mêmes commandes.
- Exécution **en arrière-plan** (thread, ou Celery si `CELERY_BROKER_URL` est défini), avec suivi en direct dans la page.
- Optimisation **multi-dépôts** en parallèle, export CSV et **feuilles de route imprimables** par chauffeur.

### IA
- **ETA probabilistes (Monte-Carlo)** – `apps/routing/ai/risk.py` : chaque tournée est rejouée des centaines de fois avec congestion aux heures de pointe, aléas par tronçon et par journée, et durées de service variables. On obtient la probabilité de livrer dans le créneau, les arrivées au P90 et le risque d'heures supplémentaires.
- **Prévision de la demande** – `apps/routing/ai/forecasting.py` :
  - Gradient Boosting entraîné sur un *ratio au niveau projeté* (tendance amortie), mélangé par stacking à un profil saisonnier ;
  - jours de fermeture détectés automatiquement ;
  - intervalle à 80 % par **prédiction conforme** ;
  - évaluation **hors échantillon** à J+7 face à la référence naïve « même jour la semaine dernière » (MAE, MAPE, couverture réelle) ;
  - importance des variables par permutation ;
  - **recommandation de flotte** sur 7 jours.

### Interface
Tableau de bord (KPI, carte du jour, prévision), création guidée d'une optimisation avec contrôle de charge, carte interactive des tournées (tracés routiers, focus par tournée), **diagramme de Gantt** de la journée, analyse de risque, gestion des commandes (recherche, filtres, import CSV géocodé), de la flotte et des dépôts.

### API REST
`/api/` (navigable) : `depots`, `vehicles`, `orders` (filtres `depot`, `status`, `date`), `jobs` (POST = lance une optimisation, `GET /api/jobs/<id>/status/`), `forecast/?depot=<id>`.

---

## Démarrage rapide

```bash
python -m venv venv
venv\Scripts\activate            # Windows  (Linux/macOS : source venv/bin/activate)
pip install -r requirements.txt

python manage.py migrate
python manage.py seed_demo --reset   # 3 hubs (Lyon, Paris, Marseille), flotte, ~7 mois d'historique
python manage.py createsuperuser     # optionnel, pour /admin
python manage.py runserver
```

Ouvrez http://127.0.0.1:8000 puis, depuis le tableau de bord, cliquez **Optimiser** sur un dépôt.

> Les données de démonstration sont **fictives** (entreprises, téléphones) ; les adresses sont réparties autour de quartiers réels.

### Configuration (`.env`, voir `.env.example`)

| Variable | Rôle | Défaut |
|---|---|---|
| `DJANGO_SECRET_KEY`, `DJANGO_DEBUG`, `DJANGO_ALLOWED_HOSTS` | sécurité Django | dev |
| `ROUTING_USE_OSRM`, `OSRM_URL` | distances routières réelles | `true`, serveur public OSRM |
| `CELERY_BROKER_URL` | exécuter les optimisations via Celery | vide = thread |
| `MAP_TILE_URL`, `MAP_TILE_ATTRIBUTION` | fond de carte | OpenStreetMap |

Le serveur OSRM public et les tuiles OpenStreetMap conviennent pour une démo. En production, utilisez votre propre instance OSRM et un fournisseur de tuiles.

### Tests

```bash
python manage.py test apps
```

Les tests couvrent :
- la faisabilité des solutions : capacités, créneaux, horaires, aucun arrêt en double ;
- les commandes impossibles, qui sont écartées sans faire échouer le plan ;
- le gain face à la référence ;
- la simulation Monte-Carlo ;
- l'apprentissage du profil hebdomadaire par la prévision ;
- le parcours complet (formulaire, calcul, pages, CSV, relance) et l'API.

---

## Architecture

```
apps/
  logistics/            dépôts, véhicules, commandes, géocodage (API Adresse), seed_demo
  routing/
    solver.py           modèle OR-Tools (CVRPTW) + référence plus proche voisin
    geo.py              matrices et tracés OSRM, cache, repli estimé
    services.py         orchestration : données → solveur → Monte-Carlo → base ; lancement async
    ai/risk.py          simulation Monte-Carlo des ETA
    ai/forecasting.py   prévision de demande + recommandation de flotte
    api.py              API REST (DRF)
    views.py            pages web
templates/              interface (design system dans static/css/styles.css)
```

## Import CSV

Colonnes : `reference, customer_name, customer_phone, delivery_address, delivery_city, delivery_postal_code, delivery_country, latitude, longitude, demand_kg, volume_m3, service_time_minutes, delivery_date, time_window_start, time_window_end, depot_id`.

Séparateur `,` ou `;`. Sans coordonnées, l'adresse est géocodée automatiquement. Exemple : `data/exemple_import.csv` (adaptez `depot_id`, affiché sur la page d'import).
