"""Référentiel de la démo : villes, flottes, quartiers et activités (tout est fictif sauf les noms de rues)."""

CITIES = [
    {
        "code": "LYO",
        "base": 38,
        "sigma_km": 0.8,
        "depot": ("Hub Lyon Gerland", "40 Rue de Gerland", "69007", "Lyon", 45.7330, 4.8340),
        "fleet": [
            ("Porteur 19 t · Lyon", "GD-101-LY", "truck", 3500, 22, 28, 0.62, 95, 290),
            ("Porteur 12 t · Lyon", "GD-102-LY", "truck", 2800, 18, 26, 0.58, 90, 270),
            ("Fourgon 20 m³ · Lyon A", "FG-201-LY", "van", 1200, 14, 20, 0.38, 60, 190),
            ("Fourgon 20 m³ · Lyon B", "FG-202-LY", "van", 1200, 14, 20, 0.38, 60, 190),
            ("Fourgon 12 m³ · Lyon", "FG-203-LY", "van", 1000, 11, 18, 0.35, 55, 175),
            ("e-Utilitaire · Lyon", "EV-301-LY", "ev", 900, 8, 14, 0.16, 55, 0),
            ("Vélo cargo · Lyon", "VC-401-LY", "bike", 180, 1.5, 10, 0.05, 35, 0),
        ],
        "zones": [
            ("69002", "Lyon", 45.7597, 4.8320, ["Rue de la République", "Rue Victor Hugo", "Rue Mercière"]),
            ("69003", "Lyon", 45.7605, 4.8570, ["Rue Garibaldi", "Cours Lafayette", "Rue Paul Bert"]),
            ("69004", "Lyon", 45.7743, 4.8318, ["Boulevard de la Croix-Rousse", "Grande Rue de la Croix-Rousse"]),
            ("69100", "Villeurbanne", 45.7665, 4.8800, ["Cours Émile Zola", "Avenue Henri Barbusse"]),
            ("69007", "Lyon", 45.7420, 4.8410, ["Avenue Jean Jaurès", "Rue de Marseille"]),
            ("69008", "Lyon", 45.7450, 4.8700, ["Avenue des Frères Lumière", "Rue Antoine Lumière"]),
            ("69009", "Lyon", 45.7740, 4.8050, ["Rue de Bourgogne", "Rue Marietton"]),
            ("69500", "Bron", 45.7380, 4.9130, ["Avenue Franklin Roosevelt", "Boulevard Pinel"]),
            ("69200", "Vénissieux", 45.6970, 4.8860, ["Avenue Jean Jaurès", "Boulevard Ambroise Croizat"]),
            ("69300", "Caluire-et-Cuire", 45.7960, 4.8460, ["Avenue Général de Gaulle", "Montée des Soldats"]),
            ("69600", "Oullins", 45.7150, 4.8080, ["Grande Rue", "Rue de la République"]),
        ],
    },
    {
        "code": "PAR",
        "base": 46,
        "sigma_km": 0.6,
        "depot": ("Hub Paris Ivry", "15 Quai Marcel Boyer", "94200", "Ivry-sur-Seine", 48.8195, 2.3925),
        "fleet": [
            ("Porteur 19 t · Paris", "GD-101-PA", "truck", 3500, 22, 26, 0.65, 100, 290),
            ("Fourgon 20 m³ · Paris A", "FG-201-PA", "van", 1200, 14, 20, 0.40, 62, 190),
            ("Fourgon 20 m³ · Paris B", "FG-202-PA", "van", 1200, 14, 20, 0.40, 62, 190),
            ("Fourgon 20 m³ · Paris C", "FG-203-PA", "van", 1200, 14, 20, 0.40, 62, 190),
            ("e-Utilitaire · Paris A", "EV-301-PA", "ev", 900, 8, 16, 0.17, 58, 0),
            ("e-Utilitaire · Paris B", "EV-302-PA", "ev", 900, 8, 16, 0.17, 58, 0),
            ("Vélo cargo · Paris", "VC-401-PA", "bike", 180, 1.5, 10, 0.05, 35, 0),
        ],
        "zones": [
            ("75011", "Paris", 48.8590, 2.3790, ["Rue Oberkampf", "Boulevard Voltaire"]),
            ("75015", "Paris", 48.8410, 2.2990, ["Rue de Vaugirard", "Rue de la Convention"]),
            ("75018", "Paris", 48.8920, 2.3440, ["Rue Ordener", "Rue Marcadet"]),
            ("75013", "Paris", 48.8290, 2.3620, ["Avenue d'Italie", "Rue de Tolbiac"]),
            ("75009", "Paris", 48.8760, 2.3380, ["Rue La Fayette", "Rue des Martyrs"]),
            ("75020", "Paris", 48.8650, 2.3990, ["Rue des Pyrénées", "Rue de Belleville"]),
            ("75017", "Paris", 48.8850, 2.3080, ["Avenue de Clichy", "Rue de Lévis"]),
            ("75005", "Paris", 48.8450, 2.3500, ["Rue Mouffetard", "Boulevard Saint-Germain"]),
            ("93100", "Montreuil", 48.8610, 2.4420, ["Rue de Paris", "Boulevard Rouget de Lisle"]),
            ("92100", "Boulogne-Billancourt", 48.8350, 2.2420, ["Route de la Reine", "Boulevard Jean Jaurès"]),
        ],
    },
    {
        "code": "MRS",
        "base": 26,
        "sigma_km": 0.5,
        "depot": ("Hub Marseille Arenc", "8 Boulevard de Paris", "13002", "Marseille", 43.3125, 5.3700),
        "fleet": [
            ("Porteur 12 t · Marseille", "GD-101-MA", "truck", 2800, 18, 24, 0.60, 92, 270),
            ("Fourgon 20 m³ · Marseille A", "FG-201-MA", "van", 1200, 14, 20, 0.38, 60, 190),
            ("Fourgon 20 m³ · Marseille B", "FG-202-MA", "van", 1200, 14, 20, 0.38, 60, 190),
            ("e-Utilitaire · Marseille", "EV-301-MA", "ev", 900, 8, 14, 0.16, 55, 0),
        ],
        "zones": [
            ("13001", "Marseille", 43.2985, 5.3800, ["La Canebière", "Rue de Rome"]),
            ("13006", "Marseille", 43.2880, 5.3820, ["Rue Paradis", "Cours Julien"]),
            ("13008", "Marseille", 43.2640, 5.3920, ["Avenue du Prado", "Avenue de Mazargues"]),
            ("13005", "Marseille", 43.2930, 5.3980, ["Boulevard Baille", "Rue Saint-Pierre"]),
            ("13004", "Marseille", 43.3060, 5.4000, ["Boulevard de la Blancarde", "Avenue des Chartreux"]),
            ("13010", "Marseille", 43.2770, 5.4230, ["Boulevard Romain Rolland", "Boulevard Mireille Lauze"]),
            ("13013", "Marseille", 43.3360, 5.4300, ["Avenue de Château-Gombert", "Boulevard Bara"]),
            ("13009", "Marseille", 43.2560, 5.4100, ["Boulevard du Redon", "Avenue de Luminy"]),
        ],
    },
]

TRADES = [
    "Boulangerie", "Pharmacie", "Épicerie", "Restaurant", "Fleuriste", "Librairie",
    "Cave", "Opticien", "Bureau", "Atelier", "Salon", "Brasserie", "Quincaillerie", "Clinique",
]
NAMES = [
    "Martin", "Bernard", "Dubois", "Moreau", "Laurent", "Lefèvre", "Girard", "Rousseau",
    "Fontaine", "Chevalier", "Garnier", "Faure", "Mercier", "Blanc", "Guerin", "Perrin",
    "Morel", "Lambert", "Bonnet", "Durand", "Petit", "Roux", "Vincent", "Fournier",
]
