"""Base de connaissances de l'assistant : questions fréquentes sur Smart Delivery.

Chaque fiche contient :
* ``questions`` : quelques formulations possibles (servent à reconnaître la question) ;
* ``keywords`` : mots-clés supplémentaires ;
* ``answer`` : la réponse, en langage simple (``**gras**`` autorisé) ;
* ``links`` : liens utiles (nom d'URL Django, libellé) ;
* ``roles`` : rôles concernés (``None`` = tout le monde) ;
* ``pages`` : pages où proposer la question en suggestion.
"""

from __future__ import annotations

from dataclasses import dataclass, field

ALL = None
STAFF = {"admin", "planner"}
ADMIN = {"admin"}
DRIVER = {"driver"}


@dataclass(frozen=True)
class Entry:
    id: str
    title: str
    questions: tuple[str, ...]
    answer: str
    keywords: str = ""
    links: tuple[tuple[str, str], ...] = ()
    roles: frozenset | None = None
    pages: tuple[str, ...] = field(default_factory=tuple)


def E(id, title, questions, answer, keywords="", links=(), roles=ALL, pages=()):
    return Entry(id, title, tuple(questions), answer.strip(), keywords,
                 tuple(links), frozenset(roles) if roles else None, tuple(pages))


ENTRIES = [
    # ------------------------------------------------------------------ Général
    E("app", "À quoi sert Smart Delivery ?",
      ["à quoi sert l'application", "c'est quoi smart delivery", "que fait ce logiciel", "présentation"],
      """Smart Delivery organise les livraisons de la journée. À partir des **commandes**, des **véhicules** et des **dépôts**, il calcule les tournées les moins coûteuses en respectant les créneaux des clients, la capacité des camions et les horaires des chauffeurs. L'IA prévient aussi des livraisons à risque (retard, client absent) et des commandes à venir.""",
      "but objectif logiciel outil", [("dashboard", "Tableau de bord"), ("routing:ai_guide", "Comprendre l'IA")], STAFF,
      ("dashboard",)),
    E("start", "Par où commencer ?",
      ["par où commencer", "comment démarrer", "première utilisation", "je suis nouveau", "comment ça marche"],
      """1. Vérifiez vos **commandes** du jour (menu Commandes).
2. Cliquez **Nouvelle optimisation**, choisissez le dépôt et la date, puis **Lancer**.
3. Le calcul prend quelques secondes : vous obtenez la carte, le planning et les indicateurs.
4. Imprimez ou envoyez les **feuilles de route** aux chauffeurs.""",
      "debut tutoriel guide aide", [("routing:optimization_job_create", "Nouvelle optimisation")], STAFF,
      ("dashboard",)),

    # -------------------------------------------------------------- Optimisation
    E("launch", "Lancer une optimisation",
      ["comment lancer une optimisation", "calculer les tournées", "créer une tournée", "planifier les livraisons", "optimiser"],
      """Menu **Nouvelle optimisation** : choisissez le **dépôt**, la **date**, l'**objectif** (coût, distance ou équilibrage), puis **Lancer l'optimisation**. Le panneau de droite indique si la flotte peut absorber la charge. Le calcul tourne en arrière-plan et la page se met à jour toute seule.""",
      "lancer calculer optimiser planifier", [("routing:optimization_job_create", "Nouvelle optimisation")], STAFF,
      ("routing:optimization_job_create", "dashboard", "routing:optimization_job_list")),
    E("objectives", "Quel objectif choisir ?",
      ["quel objectif choisir", "différence coût distance équilibrage", "objectif coût total", "c'est quoi l'équilibrage"],
      """• **Coût total** (recommandé) : kilomètres + temps des chauffeurs + coût fixe des véhicules ; utilise le moins de camions possible.
• **Distance** : le moins de kilomètres, donc moins de carburant et de CO₂.
• **Équilibrage** : des journées de durée proche entre chauffeurs, quitte à coûter un peu plus.""",
      "objectif cout distance equilibre", (), STAFF, ("routing:optimization_job_create",)),
    E("constraints", "Quelles règles sont respectées ?",
      ["quelles contraintes sont prises en compte", "le calcul respecte-t-il les créneaux", "capacité des camions", "horaires des chauffeurs"],
      """L'optimiseur respecte : le **poids** et le **volume** de chaque véhicule, le **nombre maximum d'arrêts**, les **créneaux** des clients, les **horaires de service** des chauffeurs et d'ouverture du dépôt, et le **temps passé chez chaque client**. Il utilise les vraies routes (OpenStreetMap) pour les distances et les temps de trajet.""",
      "contrainte regle capacite creneau horaire poids volume", (), STAFF, ("routing:optimization_job_create",)),
    E("time_limit", "Temps de calcul",
      ["à quoi sert le temps de calcul", "combien de temps dure le calcul", "temps de calcul maximal", "c'est long"],
      """Le **temps de calcul maximal** (10 s par défaut) est le temps laissé au moteur pour chercher la meilleure solution. Plus il est long, meilleur peut être le résultat, surtout pour beaucoup de commandes. 10 à 30 secondes suffisent en général.""",
      "temps calcul secondes duree long", (), STAFF, ("routing:optimization_job_create",)),
    E("unassigned", "Commandes non planifiées",
      ["pourquoi des commandes ne sont pas planifiées", "commande non planifiée", "commande écartée", "il manque des livraisons"],
      """Une commande est écartée quand aucun véhicule ne peut la livrer : colis **trop lourd ou trop volumineux**, **adresse non géocodée** (pas de position GPS), ou **pas assez de véhicules ou de temps** pour respecter son créneau. La raison est affichée dans l'encadré orange de la tournée. Solutions : rendre un véhicule disponible, corriger l'adresse, ou élargir le créneau.""",
      "ecartee non planifiee manquante oubliee", [("logistics:vehicle_list", "Flotte")], STAFF,
      ("routing:optimization_job_detail",)),
    E("rerun", "Relancer ou annuler une optimisation",
      ["comment relancer une optimisation", "refaire le calcul", "remettre à planifier", "supprimer une optimisation", "annuler une tournée"],
      """Sur la page d'une tournée : **Relancer** recalcule avec les mêmes commandes ; **Remettre à planifier** libère les commandes pour une autre optimisation ; **Supprimer** efface le plan et remet ses commandes à planifier.""",
      "relancer refaire annuler supprimer", (), STAFF, ("routing:optimization_job_detail",)),
    E("multi", "Optimiser tous les dépôts",
      ["optimiser tous les dépôts", "multi-dépôts", "plusieurs dépôts en même temps"],
      """Menu **Multi-dépôts** : choisissez la date, puis **Lancer sur tous les dépôts**. Une optimisation est lancée en parallèle pour chaque dépôt qui a des commandes et des véhicules disponibles.""",
      "multi depots tous plusieurs", [("routing:multi_depot_optimization", "Multi-dépôts")], STAFF,
      ("dashboard", "routing:optimization_job_list")),

    # ------------------------------------------------------------- Lire le résultat
    E("map", "Lire la carte des tournées",
      ["comment lire la carte", "que veulent dire les couleurs", "les numéros sur la carte", "pourquoi les trajets se croisent"],
      """Chaque **couleur** est un véhicule. Les **numéros** donnent l'ordre de passage chez les clients. Le carré noir est le **dépôt**. Les traits suivent les vraies routes. Des trajets peuvent se croiser à cause des **créneaux horaires** (deux véhicules dans le même quartier à des heures différentes) ou parce qu'ils empruntent les mêmes grands axes. **Cliquez sur un trait** pour voir le détail du trajet.""",
      "carte couleur numero croise trait", (), STAFF, ("routing:optimization_job_detail",)),
    E("trip_detail", "Détail d'un trajet",
      ["voir le détail d'un trajet", "immatriculation du camion", "heure de départ et d'arrivée", "temps de conduite"],
      """Sur la carte d'une tournée, **cliquez sur un trajet** (ou sur une tournée dans la liste à droite) : un panneau affiche le véhicule et son **immatriculation**, l'**heure de départ** et de **retour prévu**, le point de départ, la dernière livraison, le **temps de conduite**, le temps chez les clients, la distance et le coût.""",
      "detail trajet immatriculation plaque depart arrivee conduite", (), STAFF, ("routing:optimization_job_detail",)),
    E("gantt", "Planning de la journée",
      ["c'est quoi le planning", "diagramme de gantt", "les hachures", "les blocs colorés"],
      """Le **planning** montre chaque véhicule sur la journée : un bloc coloré = une livraison, des **hachures** = une attente avant l'ouverture du créneau du client, un contour orange ou rouge = un risque de retard.""",
      "planning gantt hachure bloc", (), STAFF, ("routing:optimization_job_detail",)),
    E("kpi_saving", "Économies et comparaison manuelle",
      ["que signifie le gain", "planification manuelle", "économies", "comment est calculé le gain", "distance naïve"],
      """Le gain compare votre plan optimisé à ce que ferait un planificateur « à la main » (aller toujours au client le plus proche, en respectant capacités et créneaux), sur les **mêmes commandes**. L'écart en kilomètres et en euros, c'est ce que l'optimisation vous fait économiser.""",
      "gain economie manuel comparaison naive", (), STAFF, ("routing:optimization_job_detail", "dashboard")),
    E("kpi_fill", "Taux de remplissage",
      ["c'est quoi le remplissage", "taux de remplissage", "utilisation des camions"],
      """Le **remplissage** est la charge transportée divisée par la capacité du véhicule (en poids). 80 à 95 % est excellent : les camions sont bien utilisés sans être surchargés.""",
      "remplissage charge capacite", (), STAFF, ("routing:optimization_job_detail", "dashboard")),
    E("kpi_ontime", "Ponctualité prévue",
      ["que veut dire ponctualité prévue", "probabilité à l'heure", "monte-carlo", "analyse de risque"],
      """La **ponctualité prévue** vient d'une simulation : chaque tournée est rejouée des centaines de fois avec des embouteillages et des imprévus au hasard. 95 % veut dire que 95 livraisons sur 100 arriveraient dans le créneau. La page **Analyse de risque** détaille les livraisons à surveiller et le risque d'heures supplémentaires.""",
      "ponctualite heure simulation monte carlo risque p90", (), STAFF, ("routing:optimization_job_detail", "routing:optimization_job_risk")),
    E("co2", "CO₂",
      ["comment est calculé le co2", "émissions", "écologie", "co2 évité"],
      """Le CO₂ est calculé à partir des kilomètres de chaque véhicule et de son émission par km (0 pour les véhicules électriques et vélos cargo). Le CO₂ « évité » correspond aux kilomètres économisés par rapport à une planification manuelle.""",
      "co2 emission carbone ecologie", (), STAFF, ("routing:optimization_job_detail", "dashboard")),
    E("export", "Exporter les tournées",
      ["exporter en excel", "télécharger les tournées", "export csv"],
      """Sur la page d'une tournée, bouton **CSV** : un fichier lisible dans Excel, avec chaque arrêt, l'heure prévue, l'adresse et le poids.""",
      "export csv excel telecharger", (), STAFF, ("routing:optimization_job_detail",)),

    # ------------------------------------------------------------ Feuille de route
    E("sheet", "Feuille de route",
      ["c'est quoi la feuille de route", "imprimer la tournée", "document pour le chauffeur", "feuille de route"],
      """La **feuille de route** est le document du chauffeur : carte de l'itinéraire avec l'**adresse exacte** de chaque livraison, l'heure de départ et d'arrivée prévue pour chaque client, le créneau et la **marge**, l'itinéraire détaillé (tourner à droite…) et une zone de signature. Bouton **Imprimer** en haut : les itinéraires se déplient tout seuls.""",
      "feuille route imprimer document chauffeur papier", (), ALL, ("routing:route_sheet", "accounts:my_routes")),
    E("gps", "Guidage GPS",
      ["comment lancer le gps", "google maps", "waze", "guidage sur téléphone", "navigation"],
      """Sur la feuille de route, chaque livraison a des boutons **Guidage Google Maps** et **Waze** : ils ouvrent l'itinéraire jusqu'à cette adresse sur votre téléphone. Le bouton en haut ouvre **toute la tournée** dans Google Maps.""",
      "gps google maps waze guidage telephone navigation", (), ALL, ("routing:route_sheet", "accounts:my_routes")),
    E("margin", "Marge et créneau",
      ["que veut dire la marge", "c'est quoi le créneau", "marge en rouge", "hors créneau"],
      """Le **créneau** est la plage horaire où le client accepte d'être livré (ex. 08:00 – 12:00). La **marge** est le temps entre votre arrivée prévue et la fin du créneau : vert = large, orange = juste, rouge = très serré. Si vous prenez du retard, appelez le client.""",
      "marge creneau horaire retard", (), ALL, ("routing:route_sheet",)),
    E("my_routes", "Mes tournées (chauffeur)",
      ["où sont mes tournées", "ma tournée du jour", "je ne vois pas ma tournée", "mes livraisons"],
      """Vos tournées sont dans **Mes tournées** : aujourd'hui en premier, puis les prochains jours. Cliquez sur **Ouvrir la feuille de route**. Si rien n'apparaît, le planificateur n'a pas encore calculé la tournée, ou aucun véhicule ne vous est attribué : prévenez votre responsable.""",
      "mes tournees ma tournee livraisons jour", [("accounts:my_routes", "Mes tournées")], DRIVER, ("accounts:my_routes",)),
    E("driver_absent", "Client absent (chauffeur)",
      ["le client est absent", "personne à l'adresse", "magasin fermé", "que faire si le client n'est pas là"],
      """Appelez d'abord le client (bouton **Appeler**). S'il ne répond pas, appuyez sur **Échec**, choisissez la raison (absent, fermé, refus, accès impossible) et prenez si possible une photo (porte fermée, avis de passage). La commande sera **replanifiée automatiquement** pour le prochain jour ouvré.""",
      "absent ferme personne client echec", (), DRIVER, ("routing:route_sheet", "tracking:driver_route")),
    E("driver_deliver", "Valider une livraison (chauffeur)",
      ["comment valider une livraison", "j'ai livré", "faire signer le client", "prendre une photo du colis", "bouton livré"],
      """Dans **Mes tournées**, ouvrez votre tournée et appuyez sur **Démarrer ma tournée**. À chaque client : **Je suis arrivé**, puis **Livré**. Faites signer le client avec le doigt sur l'écran et, si besoin, prenez une photo du colis déposé. L'heure et la position sont enregistrées automatiquement.""",
      "livre valider signature photo signer demarrer", [("accounts:my_routes", "Mes tournées")], DRIVER,
      ("accounts:my_routes", "tracking:driver_route")),
    E("driver_offline", "Pas de réseau (chauffeur)",
      ["je n'ai pas de réseau", "pas de connexion", "hors ligne", "l'application ne répond pas"],
      """Continuez normalement : vos actions (livré, échec, photos) sont **gardées sur le téléphone** et envoyées automatiquement dès que le réseau revient. Un bandeau orange indique combien d'actions attendent. Gardez la page ouverte.""",
      "reseau connexion hors ligne offline internet", (), DRIVER, ("tracking:driver_route",)),
    E("driver_gps", "Partage de position (chauffeur)",
      ["pourquoi partager ma position", "ma position est suivie", "localisation gps", "autoriser la localisation"],
      """Pendant la tournée, votre position est envoyée environ **une fois par minute**, uniquement quand la page de la tournée est ouverte et que la tournée est démarrée. Elle sert au planificateur à suivre l'avancement et à prévenir les clients en cas de retard. Elle s'arrête quand vous terminez la tournée.""",
      "position gps localisation suivi vie privee", (), DRIVER, ("tracking:driver_route",)),
    E("live_tracking", "Suivi en direct (planificateur)",
      ["comment suivre les tournées en direct", "où sont les camions", "suivi en direct", "voir les livraisons faites", "retard d'une tournée"],
      """Menu **Suivi en direct** : la carte montre la dernière position de chaque véhicule, les livraisons faites (vert), les échecs (rouge) et celles à venir (gris). La liste indique l'avancement, le **retard estimé** et le prochain client. La page se met à jour toute seule toutes les 30 secondes.""",
      "suivi direct camion position avancement retard temps reel", [("tracking:live", "Suivi en direct")], STAFF,
      ("tracking:live", "dashboard")),
    E("proof", "Preuves de livraison",
      ["voir la signature du client", "preuve de livraison", "photo de livraison", "le client dit ne pas avoir reçu"],
      """Sur la page d'une tournée, colonne **Sur le terrain** (ou dans le Suivi en direct, en cliquant sur un point vert) : liens **signature** et **photo** enregistrées par le chauffeur, avec l'heure exacte. Ces fichiers ne sont visibles que par les planificateurs, les administrateurs et le chauffeur concerné.""",
      "preuve signature photo recu contestation", (), STAFF, ("routing:optimization_job_detail", "tracking:live")),

    # --------------------------------------------------------------------- IA
    E("ai_what", "Qu'est-ce que l'IA fait ?",
      ["c'est quoi l'ia", "à quoi sert l'intelligence artificielle", "que fait l'ia", "comment marche l'ia"],
      """L'IA a « appris » à partir des livraisons passées. Elle **prévient à l'avance** : livraisons qui risquent d'être en retard, clients souvent absents, temps réellement nécessaire chez chaque client, et commandes qui vont probablement arriver. Elle **conseille**, elle ne décide rien à votre place.""",
      "ia intelligence artificielle apprentissage", [("routing:ai_guide", "Comprendre l'IA en 3 minutes")], STAFF,
      ("routing:ai_center", "routing:ai_guide", "dashboard")),
    E("ai_alerts", "Que faire d'une alerte de l'IA ?",
      ["que faire d'une alerte", "l'ia me conseille de surveiller", "pourquoi cette alerte", "alerte client absent"],
      """Lisez la raison indiquée (ex. « client souvent absent », « heure de pointe ») et suivez l'action conseillée : **appeler** ou **envoyer un SMS** la veille au client, ou **prévenir** d'un possible décalage. Une alerte n'est pas une erreur du planning, c'est une information pour agir à temps.""",
      "alerte surveiller risque conseil", (), STAFF, ("routing:optimization_job_detail", "routing:optimization_job_risk")),
    E("ai_chance", "« 1 chance sur 8 »",
      ["que veut dire 1 chance sur 8", "c'est quoi une probabilité", "pourquoi un pourcentage", "niveau de risque"],
      """« 1 chance sur 8 » veut dire que, sur 8 livraisons de ce type, environ 1 pose problème. C'est une **tendance**, pas une certitude. Les niveaux : **Faible** (rien à faire), **À surveiller** (un SMS suffit), **Élevé** (agir avant le départ).""",
      "chance probabilite pourcentage niveau faible eleve", (), STAFF, ("routing:optimization_job_detail", "routing:ai_center")),
    E("ai_reliability", "Fiabilité de l'IA",
      ["l'ia est-elle fiable", "que veulent dire les étoiles", "l'ia peut-elle se tromper", "note de fiabilité"],
      """Chaque modèle a une **note sur 5 étoiles**, calculée comme un examen surprise : on le teste sur les 4 dernières semaines, qu'il n'a jamais vues. L'IA peut se tromper sur une livraison précise, mais ses chiffres sont justes sur l'ensemble de la journée. Plus l'historique est riche, plus elle est précise.""",
      "fiable etoile note erreur se tromper", [("routing:ai_center", "Centre IA")], STAFF, ("routing:ai_center",)),
    E("ai_update", "Mettre à jour l'IA",
      ["comment mettre à jour l'ia", "réentraîner les modèles", "l'ia est-elle à jour", "mise à jour de l'ia"],
      """Dans le **Centre IA**, bouton **Mettre à jour l'IA** (réservé aux administrateurs) : l'IA réapprend à partir des livraisons les plus récentes, en environ une minute. Faites-le régulièrement, par exemple chaque semaine.""",
      "mettre a jour reentrainer entrainer modele", [("routing:ai_center", "Centre IA")], STAFF, ("routing:ai_center",)),
    E("ai_service", "Temps de service prédit",
      ["c'est quoi le temps de service", "temps sur place", "optimiser avec l'ia", "case optimiser avec l'ia"],
      """Le temps saisi à la commande est souvent trop optimiste. Avec **Optimiser avec l'IA** coché, le calcul utilise le temps **réellement** nécessaire chez chaque client (colis lourd, restaurant, stationnement difficile) : les horaires annoncés sont plus justes.""",
      "temps service sur place optimiser avec ia", (), STAFF, ("routing:optimization_job_create",)),
    E("ai_anticipation", "Commandes probables",
      ["c'est quoi les commandes probables", "qui va commander", "commandes à venir", "anticiper les commandes"],
      """La page **Commandes probables** montre, pour un jour à venir, les commandes **déjà reçues** et celles que l'IA **s'attend encore à recevoir**, client par client (« commande souvent le mardi ») et par quartier. Utile pour prévoir assez de véhicules.""",
      "commandes probables anticiper venir prevoir", [("routing:anticipation", "Commandes probables")], STAFF,
      ("routing:anticipation", "dashboard")),
    E("ai_forecast", "Prévision de la demande",
      ["prévision de la demande", "combien de commandes dans deux semaines", "prévoir le volume", "renfort de véhicules"],
      """La **Prévision de demande** annonce le nombre de commandes jour par jour sur 14 jours, avec une fourchette, et recommande le **nombre de véhicules** nécessaires (avec un conseil « prévoir un renfort » si besoin).""",
      "prevision demande volume renfort vehicules", [("routing:demand_prediction", "Prévision de demande")], STAFF,
      ("routing:demand_prediction",)),
    E("ai_data", "Données utilisées par l'IA",
      ["quelles données utilise l'ia", "mes données sont-elles envoyées", "confidentialité", "données personnelles"],
      """L'IA apprend uniquement à partir de **vos** données : commandes, livraisons passées, véhicules, plus la météo prévue (Open-Meteo, qui ne reçoit que la position du dépôt). Pour les itinéraires, les **coordonnées GPS** des adresses sont envoyées au service cartographique OSRM. Les **noms et téléphones** des clients ne sont jamais envoyés à l'extérieur.""",
      "donnees confidentialite vie privee envoye rgpd", (), STAFF, ("routing:ai_guide",)),

    # -------------------------------------------------------- Commandes / flotte
    E("orders_import", "Importer des commandes",
      ["comment importer des commandes", "importer un fichier csv", "charger un fichier excel", "ajouter beaucoup de commandes"],
      """Menu **Commandes** → **Importer CSV**. Le fichier doit contenir les colonnes indiquées sur la page (référence, client, adresse, poids, date, créneau, dépôt…). Les adresses sans coordonnées GPS sont **géocodées automatiquement**.""",
      "importer csv excel fichier", [("logistics:order_import", "Importer des commandes")], STAFF,
      ("logistics:order_list", "logistics:order_import")),
    E("orders_create", "Créer ou modifier une commande",
      ["créer une commande", "ajouter une commande", "modifier une commande", "changer l'adresse"],
      """Menu **Commandes** → **Nouvelle commande**, ou ouvrez une commande puis **Modifier**. Laissez latitude et longitude vides : l'adresse est placée sur la carte automatiquement.""",
      "creer ajouter modifier commande adresse", [("logistics:order_create", "Nouvelle commande")], STAFF,
      ("logistics:order_list",)),
    E("orders_status", "Statuts des commandes",
      ["que veulent dire les statuts", "commande planifiée", "à planifier", "commande livrée"],
      """• **À planifier** : en attente d'une optimisation.
• **Planifiée** : intégrée à une tournée.
• **Livrée** / **Annulée** : terminée.
Le badge rouge **GPS** signale une adresse sans position : elle ne pourra pas être planifiée.""",
      "statut planifiee livree annulee gps", (), STAFF, ("logistics:order_list",)),
    E("vehicle_unavailable", "Véhicule indisponible",
      ["un camion est en panne", "rendre un véhicule indisponible", "véhicule en maintenance", "retirer un camion"],
      """Menu **Flotte** : cliquez sur le badge **Disponible** du véhicule pour le passer en **Indisponible**. Il ne sera plus utilisé dans les prochaines optimisations. Relancez ensuite l'optimisation du jour si elle était déjà calculée.""",
      "panne indisponible maintenance camion vehicule", [("logistics:vehicle_list", "Flotte")], STAFF,
      ("logistics:vehicle_list",)),
    E("vehicle_add", "Ajouter un véhicule ou un dépôt",
      ["ajouter un véhicule", "ajouter un camion", "créer un dépôt", "modifier un véhicule"],
      """Réservé aux **administrateurs** : menu **Flotte** → **Nouveau véhicule** (capacités, horaires, coûts, chauffeur attribué), ou **Dépôts** → **Nouveau dépôt**.""",
      "ajouter vehicule camion depot creer", [("logistics:vehicle_create", "Nouveau véhicule")], ADMIN,
      ("logistics:vehicle_list", "logistics:depot_list")),
    E("vehicle_add_planner", "Ajouter un véhicule (planificateur)",
      ["ajouter un véhicule", "ajouter un camion", "créer un dépôt"],
      """L'ajout et la modification des véhicules et des dépôts sont réservés aux **administrateurs**. Vous pouvez en revanche rendre un véhicule **disponible ou indisponible** depuis le menu Flotte.""",
      "ajouter vehicule camion depot", [("logistics:vehicle_list", "Flotte")], {"planner"}, ("logistics:vehicle_list",)),

    # --------------------------------------------------------------- Comptes
    E("roles", "Les rôles",
      ["quels sont les rôles", "différence administrateur planificateur chauffeur", "qui peut faire quoi", "droits d'accès"],
      """• **Administrateur** : tout, y compris utilisateurs, dépôts, véhicules et mise à jour de l'IA.
• **Planificateur** : commandes, optimisations, tournées, prévisions et IA.
• **Chauffeur** : ses tournées et ses feuilles de route uniquement.""",
      "role droit acces administrateur planificateur chauffeur", (), ALL, ()),
    E("users_admin", "Ajouter un chauffeur ou un planificateur",
      ["créer un utilisateur", "ajouter un chauffeur", "ajouter un planificateur", "créer des identifiants",
       "donner accès à quelqu'un", "nouveau chauffeur", "attribuer un véhicule à un chauffeur", "désactiver un compte"],
      """Menu **Utilisateurs** → **Ajouter un chauffeur** (ou **Ajouter un planificateur**) :
1. Saisissez le prénom et le nom : l'**identifiant** est proposé tout seul (ex. karim.benali).
2. Pour un chauffeur, choisissez son **véhicule**.
3. Laissez « **Générer un mot de passe automatiquement** » et cliquez **Créer le compte**.
4. Une **fiche d'accès** s'affiche une seule fois : imprimez-la ou copiez-la pour la remettre à la personne.
À sa première connexion, la personne choisira son propre mot de passe. Pour bloquer un accès : ouvrez le compte et décochez **Compte actif**.""",
      "creer utilisateur compte chauffeur acces desactiver", [("accounts:user_list", "Utilisateurs")], ADMIN,
      ("accounts:user_list",)),
    E("password", "Mot de passe",
      ["changer mon mot de passe", "mot de passe oublié", "réinitialiser le mot de passe", "je n'arrive pas à me connecter"],
      """Pour **changer** votre mot de passe : lien **Mot de passe** dans le menu. En cas d'**oubli**, demandez à un administrateur : il ouvre votre compte, coche **Générer un nouveau mot de passe** et vous remet la nouvelle fiche d'accès ; vous choisirez ensuite le vôtre. Après 5 essais ratés, la connexion est bloquée 15 minutes.""",
      "mot de passe oublie changer connexion bloque", [("accounts:password_change", "Changer mon mot de passe")], ALL, ()),
    E("logout", "Se déconnecter",
      ["comment me déconnecter", "se déconnecter", "quitter", "déconnexion"],
      """Bouton **Déconnexion** en haut à droite de chaque page (et en bas du menu). Pensez à vous déconnecter sur un ordinateur partagé.""",
      "deconnecter deconnexion quitter sortir", (), ALL, ()),
    E("api", "API",
      ["y a-t-il une api", "connecter un autre logiciel", "intégration", "api rest"],
      """Oui : l'API REST est accessible sur **/api/** pour les planificateurs et administrateurs connectés (commandes, véhicules, optimisations, prévisions). Elle permet de relier Smart Delivery à un ERP ou à un site de vente en ligne.""",
      "api rest integration erp logiciel", (), STAFF, ()),
]

GREETINGS = ("bonjour", "salut", "hello", "bonsoir", "coucou", "hey")
THANKS = ("merci", "super", "parfait", "genial", "top", "ok merci")
