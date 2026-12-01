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

### IA prédictive (Centre IA)
Cinq modèles appris sur l'historique réel des livraisons (Gradient Boosting, scikit-learn). Ils sont évalués sur les 28 derniers jours, que les modèles n'ont jamais vus, et réentraînables depuis l'interface ou avec `python manage.py train_models`.

| Modèle | Prédit | Utilisation | Démo (hors échantillon) |
|---|---|---|---|
| **Retards** | probabilité qu'un arrêt planifié soit en retard (> 15 min ou hors créneau) | alertes par arrêt, avec les raisons | AUC 0,89 ; les 10 % d'arrêts les plus risqués concentrent 44 % des retards |
| **Retard attendu** | minutes de retard par arrêt | heure d'arrivée réaliste | MAE 6,0 min vs 9,6 (−37 %) |
| **Échecs de livraison** | client absent, fermé, refus, accès | appel ou SMS de confirmation, éviter un 2ᵉ passage | AUC 0,71 ; top 10 % = 25 % des échecs (base 6,7 %) |
| **Temps de service** | temps réellement passé chez le client | **utilisé par l'optimiseur** à la place du temps déclaré | MAE 2,5 min vs 4,1 (−40 %) |
| **Commandes probables** | probabilité que chaque client commande à J+1…J+7 | volume attendu par client et par quartier | AUC 0,90 ; total journalier meilleur que la référence J-7 |

Variables utilisées :
- **contexte de la tournée** : heure prévue, rang de l'arrêt, distance depuis l'arrêt précédent, type de véhicule ;
- **contexte du jour** : quartier, jour de la semaine, pluie (prévisions **Open-Meteo**) ;
- **commande** : créneau, colis ;
- **client** : son historique, calculé **sans fuite d'information** (uniquement à partir de ses livraisons antérieures).

Chaque alerte est expliquée par occultation : on remplace une variable par sa valeur typique et on mesure la baisse du risque. Exemple : « Client : 5 échecs sur 54 livraisons (+3 pts) ».

### Autres modèles
- **ETA probabilistes (Monte-Carlo)** – `apps/routing/ai/risk.py` : chaque tournée est rejouée des centaines de fois avec congestion aux heures de pointe, aléas par tronçon et par journée, et durées de service variables. On obtient la probabilité de livrer dans le créneau, les arrivées au P90 et le risque d'heures supplémentaires.
- **Prévision de la demande** – `apps/routing/ai/forecasting.py` :
  - Gradient Boosting entraîné sur un *ratio au niveau projeté* (tendance amortie), mélangé par stacking à un profil saisonnier ;
  - jours de fermeture détectés automatiquement ;
  - intervalle à 80 % par **prédiction conforme** ;
  - évaluation **hors échantillon** à J+7 face à la référence naïve « même jour la semaine dernière » (MAE, MAPE, couverture réelle) ;
  - importance des variables par permutation ;
  - **recommandation de flotte** sur 7 jours.

### Suivi des livraisons sur le terrain
- **Chauffeur** (page mobile « Ma tournée », depuis « Mes tournées ») :
  - boutons Démarrer, **Je suis arrivé**, **Livré** (signature au doigt, photo, nom du réceptionnaire) et **Échec** (raison, note, photo) ;
  - guidage, appel du client, position GPS partagée environ une fois par minute pendant la tournée ;
  - **hors connexion**, les actions restent sur le téléphone et partent quand le réseau revient.
- **Planificateur** (menu « Suivi en direct ») : position des véhicules, livraisons faites ou en échec, avancement et retard estimé par tournée, mis à jour toutes les 30 s. Les preuves (signature, photo) sont visibles depuis la tournée.
- **IA et replanification** : chaque livraison validée devient un résultat « terrain » qui sert à l'apprentissage. Une commande en échec repasse « à planifier » pour le prochain jour ouvré.
- **Preuves** : rangées dans `var/media/` (non versionné) et servies uniquement aux planificateurs, administrateurs et au chauffeur concerné. Les fichiers sont vérifiés (vraies images, 8 Mo maximum).
- **Démo** : `python manage.py simulate_live_day [--at 14:30] [--reset]` fait avancer les tournées du jour (résultats marqués « simulation »).
- **En production** : la géolocalisation des téléphones exige le **HTTPS**, et l'application doit être en ligne pour être joignable depuis le terrain.

### Assistant de discussion
Le bouton **« Une question ? »**, présent sur toutes les pages, ouvre un assistant pour tous les rôles.
- **Base de connaissances intégrée** (`apps/assistant/knowledge.py`) : une quarantaine de fiches en langage simple, filtrées selon le rôle.
- **Hors ligne** : le moteur tolère les fautes de frappe et les formulations libres (n-grammes TF-IDF). Il signale honnêtement une question qu'il ne comprend pas, ou ambiguë, au lieu de deviner.
- **Données en direct** : « combien de commandes aujourd'hui ? », « mes tournées », « véhicules disponibles »…
- **Suggestions** adaptées à la page ouverte ; la conversation est conservée d'une page à l'autre.
- **Option** : si une question sort de la base, **Claude** (modèle `claude-opus-5-5`) peut y répondre. Activation : `ASSISTANT_LLM_ENABLED=true` plus des identifiants Anthropic. L'option est désactivée par défaut, limitée à 30 questions par heure et par utilisateur, et n'envoie jamais le nom, le téléphone ni l'adresse d'un client.

### Interface
Tableau de bord (KPI, carte du jour, prévision), création guidée d'une optimisation avec contrôle de charge, carte interactive des tournées (tracés routiers, focus par tournée), **diagramme de Gantt** de la journée, analyse de risque, gestion des commandes (recherche, filtres, import CSV géocodé), de la flotte et des dépôts.

### API REST
`/api/` (navigable) : `depots`, `vehicles`, `orders` (filtres `depot`, `status`, `date`), `jobs` (POST = lance une optimisation, `GET /api/jobs/<id>/status/`, prédictions IA par arrêt), `forecast/?depot=<id>`, `ai/models/`, `ai/anticipation/?depot=<id>&date=AAAA-MM-JJ`.

---

## Démarrage rapide

```bash
python -m venv venv
venv\Scripts\activate            # Windows  (Linux/macOS : source venv/bin/activate)
pip install -r requirements.txt

python manage.py migrate
python manage.py seed_demo --reset   # 3 hubs, ~800 clients, ~7 mois d'historique + entraînement de l'IA (≈ 1 min)
python manage.py createsuperuser     # optionnel, pour /admin
python manage.py runserver
```

Ouvrez http://127.0.0.1:8000 et connectez-vous. `seed_demo` crée des comptes de démonstration, dont les identifiants sont écrits dans `var/demo_credentials.txt` (fichier local, ignoré par Git). Depuis le tableau de bord, cliquez ensuite sur **Optimiser** pour un dépôt.

### Connexion et rôles

Toutes les pages et l'API exigent une connexion.

| Rôle | Accès |
|---|---|
| **Administrateur** | Tout : utilisateurs (menu « Utilisateurs »), dépôts, véhicules, mise à jour de l'IA, administration Django |
| **Planificateur** | Commandes, optimisations, tournées, prévisions, IA, API |
| **Chauffeur** | Uniquement « Mes tournées » et les feuilles de route des véhicules qui lui sont attribués |

- **Attribuer les rôles** : les rôles correspondent à des groupes Django. Un superutilisateur (`createsuperuser`) est toujours administrateur. L'administrateur attribue rôles et véhicules depuis la page « Utilisateurs ».
- **Ajouter un chauffeur ou un planificateur** (administrateur) : page **Utilisateurs**, boutons **Ajouter un chauffeur** et **Ajouter un planificateur**.
  - L'identifiant est proposé à partir du prénom et du nom (`prenom.nom`, rendu unique).
  - Le mot de passe est généré automatiquement (ex. `Kx7m-Pq2v-Zt9a`).
  - Une **fiche d'accès** imprimable s'affiche **une seule fois**.
  - La personne doit choisir son propre mot de passe à sa première connexion ; l'API lui est fermée tant qu'elle ne l'a pas fait.
  - En cas d'oubli, cochez « Générer un nouveau mot de passe » sur la fiche de l'utilisateur.
- **Mots de passe** : 10 caractères au minimum, ni courants, ni uniquement des chiffres.
- **Blocage** : 15 minutes après 5 échecs de connexion.
- **Session** : 12 heures.
- **Comptes de démo** : `python manage.py create_demo_users` les crée ; avec `--reset`, il régénère leurs mots de passe.

> Les données de démonstration sont **fictives** (entreprises, téléphones) ; les adresses sont réparties autour de quartiers réels.
> L'historique d'exécution (retards, échecs, temps sur place) est **simulé** par `apps/logistics/simulation.py` selon un mécanisme caché (heures de pointe, congestion de quartier, pluie, propension d'absence de chaque client…). Les modèles ne le connaissent pas et doivent le réapprendre. Avec de vraies données, il suffit d'alimenter `DeliveryOutcome` et de réentraîner.

### Configuration (`.env`, voir `.env.example`)

| Variable | Rôle | Défaut |
|---|---|---|
| `DJANGO_SECRET_KEY`, `DJANGO_DEBUG`, `DJANGO_ALLOWED_HOSTS` | sécurité Django | dev |
| `ROUTING_USE_OSRM`, `OSRM_URL` | distances routières réelles | `true`, serveur public OSRM |
| `CELERY_BROKER_URL` | exécuter les optimisations via Celery | vide = thread |
| `MAP_TILE_URL`, `MAP_TILE_ATTRIBUTION` | fond de carte | OpenStreetMap |
| `WEATHER_ENABLED` | prévisions de pluie Open-Meteo pour les modèles | `true` |
| `ML_MODELS_DIR` | dossier des modèles entraînés | `var/models` |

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

## Mise en ligne (Render)

Le fichier [`render.yaml`](render.yaml) décrit l'application web (Gunicorn + WhiteNoise) et sa base PostgreSQL.

1. Sur [render.com](https://render.com) : **New + → Blueprint**, choisir ce dépôt, puis **Apply**.
2. Au premier démarrage, `python manage.py ensure_demo` prépare l'instance en arrière-plan (environ 2 à 3 minutes) :
   compte administrateur `admin`, données de démonstration, entraînement de l'IA, tournées du jour optimisées et avancement simulé.
3. Les mots de passe sont générés par Render : onglet **Environment** du service,
   `DJANGO_ADMIN_PASSWORD` (compte `admin`) et `DEMO_PASSWORD` (comptes `admin.demo`, `planif.demo`, `chauffeur.lyon`…).

Limites de l'offre gratuite : mise en veille après 15 minutes sans visite (réveil en environ 1 minute),
disque éphémère (photos et signatures perdues au redémarrage, l'IA est réentraînée automatiquement),
base PostgreSQL gratuite limitée dans le temps. La démo se régénère d'elle-même quand ses commandes sont passées.

---

## Architecture

```
apps/
  logistics/            dépôts, véhicules, clients, commandes, résultats de livraison, géocodage
    simulation.py       simulateur d'activité réaliste (démo) ; commande seed_demo
  routing/
    solver.py           modèle OR-Tools (CVRPTW) + référence plus proche voisin
    geo.py              matrices et tracés OSRM, cache, repli estimé
    services.py         orchestration : données → solveur → Monte-Carlo → base ; lancement async
    ai/risk.py          simulation Monte-Carlo des ETA
    ai/forecasting.py   prévision de demande + recommandation de flotte
    ai/stop_models.py   retards, retard attendu, échecs, temps de service + explications
    ai/propensity.py    commandes probables par client (J+1…J+7)
    ai/anticipation.py  volume attendu par client et par quartier
    ai/weather.py       prévisions de pluie Open-Meteo
    ai/training.py      entraînement de tous les modèles (train_models, bouton Centre IA)
    api.py              API REST (DRF)
    views.py            pages web
templates/              interface (design system dans static/css/styles.css)
```

## Import CSV

Colonnes : `reference, customer_name, customer_phone, delivery_address, delivery_city, delivery_postal_code, delivery_country, latitude, longitude, demand_kg, volume_m3, service_time_minutes, delivery_date, time_window_start, time_window_end, depot_id`.

Séparateur `,` ou `;`. Sans coordonnées, l'adresse est géocodée automatiquement. Exemple : `data/exemple_import.csv` (adaptez `depot_id`, affiché sur la page d'import).
