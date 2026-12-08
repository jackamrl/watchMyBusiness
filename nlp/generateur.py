# ruff: noqa: E501  (tables de phrases : une phrase par élément, plus lisible sur une ligne)
"""Avis de démonstration générés pour un restaurant (sans Apify, sans modèle externe).

Le type de cuisine est déduit du nom saisi (« O'Tacos » → tacos, « Sakura Sushi » →
japonais…) ; les avis parlent des vrais plats de ce type, citent le restaurant et sa
ville, et imitent le style des avis Google Maps : longueurs très variables, ton
familier ou soigné, emojis, majuscules de colère, avis sans accents, contexte de la
visite (« venu un samedi soir avec des potes »), bloc de notes Nourriture / Service /
Ambiance, quelques avis de touristes en anglais.

Ils sont assemblés autour d'un « profil » : points forts, points faibles et un épisode
qui évolue dans le temps (l'attente qui se dégrade quelques semaines, puis s'améliore),
pour que le tableau de bord montre des tendances réalistes.

Chaque avis porte son étiquette de vérité (`etiquette`, `source_etiquette:
"generateur"`) : on mesure notre modèle sur ce nouveau restaurant et on simule des
corrections. Ces avis restent SYNTHÉTIQUES : `source: "Démo"` dans les données.

    python -m nlp generer-avis --nom "O'Tacos" --ville Lyon      # type déduit du nom
"""

from __future__ import annotations

import json
import math
import random
import re
import secrets
import unicodedata
from datetime import date, timedelta
from pathlib import Path

# --------------------------------------------------------------------------- #
# Vocabulaire par type de restaurant
# --------------------------------------------------------------------------- #
# extras : phrases propres au type, ajoutées aux phrases génériques du même thème.
TYPES: dict[str, dict] = {
    "tacos": {
        "libelle": "Tacos", "nom": "O'Tacos", "court": "tacos", "prix": (8, 16),
        "tranche": "10–20 €", "par_semaine": 34, "repas": ["Déjeuner", "Dîner", "Autre"],
        "mots": ["tacos", "o'tacos", "otacos"],
        "plats": ["le tacos XL", "le tacos M cordon bleu", "le giga tacos", "le tacos viande hachée",
                  "le tacos tenders", "les nuggets", "le menu tacos frites boisson", "le tacos merguez"],
        "desserts": ["le tiramisu", "le cookie", "le brownie"],
        "contexte": ["Après le foot avec les potes.", "Petit creux en sortant du ciné.",
                     "Commandé un soir de match.", "Pause déj rapide entre deux cours."],
        "extras": {
            "qualite_cuisine": {
                "positif": ["La sauce fromagère est incroyable, bien coulante.", "Tacos bien garni, la viande est bien assaisonnée.",
                            "Le tacos XL est énorme, impossible de le finir.", "Frites dans le tacos bien croustillantes, sauce algérienne au top."],
                "negatif": ["Tacos sec, presque pas de sauce fromagère.", "Viande trop salée et frites molles dans le tacos.",
                            "Le tacos était à moitié vide, que des frites dedans.", "Le cordon bleu avait un goût de réchauffé."]},
            "attente": {
                "positif": ["Commande à la borne et servi en 5 minutes."],
                "negatif": ["30 minutes après avoir commandé à la borne, alors qu'il n'y avait personne.",
                            "On appelle les numéros dans le désordre, on a attendu une éternité."]},
            "emporter": {
                "positif": ["Commandé sur Uber Eats, arrivé bien chaud et bien emballé."],
                "negatif": ["Commandé sur Uber Eats : arrivé froid et il manquait les frites."]},
            "prix": {
                "positif": ["Le menu étudiant est vraiment rentable."],
                "negatif": ["{prix_haut} € le tacos XL maintenant, ça devient abusé."]},
        },
    },
    "kebab": {
        "libelle": "Kebab", "nom": "Istanbul Kebab", "court": "kebab", "prix": (7, 14),
        "tranche": "1–10 €", "par_semaine": 26, "repas": ["Déjeuner", "Dîner", "Autre"],
        "mots": ["kebab", "grec", "doner", "döner", "durum", "istanbul", "anatolie"],
        "plats": ["le kebab galette", "l'assiette kebab", "le sandwich grec", "le durum poulet",
                  "le kebab sauce blanche", "les frites maison"],
        "desserts": ["la baklava", "le tiramisu"],
        "contexte": ["Après une soirée, vers 2h du matin.", "Pause déj du samedi."],
        "extras": {
            "qualite_cuisine": {
                "positif": ["La viande est grillée à la broche devant toi, pain maison bien chaud.", "Sauce blanche maison, ça change tout."],
                "negatif": ["Viande sèche et grasse, pain industriel.", "Les crudités n'étaient pas fraîches du tout."]},
            "prix": {"positif": ["Kebab frites boisson à {prix} €, imbattable."]},
        },
    },
    "pizzeria": {
        "libelle": "Pizzeria", "nom": "Pizzeria Bella Napoli", "court": "pizza", "prix": (14, 32),
        "tranche": "20–30 €", "par_semaine": 28, "repas": ["Déjeuner", "Dîner"],
        "mots": ["pizz", "napoli", "trattoria", "italia", "pasta", "luigi", "mamma", "roma", "vesuvio"],
        "plats": ["la margherita", "la quatre fromages", "la calzone", "la pizza à la truffe",
                  "les pâtes carbonara", "les lasagnes maison", "la reine", "la burrata"],
        "desserts": ["le tiramisu", "la panna cotta", "le cannolo"],
        "contexte": ["Dîner en amoureux un vendredi soir.", "Anniversaire d'un ami, on était 8."],
        "extras": {
            "qualite_cuisine": {
                "positif": ["La pâte est fine et bien croustillante, cuite au feu de bois.", "Une vraie pizza napolitaine, la mozzarella est excellente."],
                "negatif": ["Pâte molle et pas assez cuite au centre.", "Trop de sauce tomate, on ne sentait plus rien d'autre."]},
        },
    },
    "sushi": {
        "libelle": "Restaurant japonais", "nom": "Sakura Sushi", "court": "japonais", "prix": (16, 45),
        "tranche": "20–30 €", "par_semaine": 26, "repas": ["Déjeuner", "Dîner"],
        "mots": ["sushi", "sakura", "tokyo", "japan", "japon", "ramen", "maki", "osaka", "kyoto", "wasabi"],
        "plats": ["le plateau de sushis", "les makis saumon", "le chirashi", "les ramens",
                  "les california rolls", "le menu brochettes", "les gyozas"],
        "desserts": ["le mochi", "la glace au thé vert"],
        "contexte": ["Commandé pour un dîner à la maison.", "Déjeuner d'affaires."],
        "extras": {
            "qualite_cuisine": {
                "positif": ["Le poisson est ultra frais, ça fond en bouche.", "Riz parfaitement assaisonné, on sent le savoir-faire."],
                "negatif": ["Riz trop sec et poisson qui n'avait pas l'air frais.", "Les makis tombaient en morceaux dès qu'on les prenait."]},
        },
    },
    "burger": {
        "libelle": "Burger", "nom": "Big Smash Burger", "court": "burger", "prix": (12, 28),
        "tranche": "10–20 €", "par_semaine": 28, "repas": ["Déjeuner", "Dîner"],
        "mots": ["burger", "smash", "five guys", "fernand", "diner", "grill"],
        "plats": ["le cheeseburger", "le burger maison", "le bacon burger", "les frites maison",
                  "le burger végétarien", "le double smash"],
        "desserts": ["le cookie", "le cheesecake", "le milkshake vanille"],
        "contexte": ["Venu après le sport.", "Soirée entre potes."],
        "extras": {
            "qualite_cuisine": {
                "positif": ["Pain brioché moelleux et viande juteuse, un régal.", "Les frites maison sont croustillantes, parmi les meilleures du quartier."],
                "negatif": ["Steak trop cuit et frites molles.", "Le pain était sec et le fromage même pas fondu."]},
        },
    },
    "creperie": {
        "libelle": "Crêperie", "nom": "Crêperie Ty Breizh", "court": "crêperie", "prix": (11, 26),
        "tranche": "10–20 €", "par_semaine": 22, "repas": ["Déjeuner", "Dîner"],
        "mots": ["crep", "crêp", "breizh", "galette", "bretagne", "ty ", "armor"],
        "plats": ["la complète", "la galette saucisse", "la galette chèvre-miel",
                  "la crêpe beurre sucre", "la galette forestière"],
        "desserts": ["la crêpe caramel beurre salé", "la crêpe Suzette", "le far breton"],
        "contexte": ["Goûter du dimanche en famille.", "Déjeuner avant une balade."],
        "extras": {
            "qualite_cuisine": {
                "positif": ["Galettes bien croustillantes, comme en Bretagne.", "Le caramel beurre salé maison est une merveille."],
                "negatif": ["Galette pâteuse et beaucoup trop grasse.", "Crêpe brûlée sur les bords et crue au milieu."]},
        },
    },
    "brasserie": {
        "libelle": "Brasserie", "nom": "Brasserie du Marché", "court": "brasserie", "prix": (18, 42),
        "tranche": "20–30 €", "par_semaine": 26, "repas": ["Déjeuner", "Dîner", "Brunch"],
        "mots": ["brasserie", "bistro", "bistrot", "café", "cafe", "comptoir", "taverne"],
        "plats": ["l'entrecôte", "le tartare", "le croque-monsieur", "le confit de canard",
                  "la salade César", "le burger de la maison", "l'œuf mayo"],
        "desserts": ["la mousse au chocolat", "le café gourmand", "la tarte Tatin"],
        "contexte": ["Déjeuner de travail.", "Brunch du dimanche."],
        "extras": {
            "qualite_cuisine": {
                "positif": ["Cuisine de brasserie comme on l'aime, généreuse et bien faite.", "Viande cuite exactement comme demandé."],
                "negatif": ["Viande nerveuse et frites visiblement surgelées.", "Sauce sortie d'un sachet, ça se sent tout de suite."]},
        },
    },
    "indien": {
        "libelle": "Restaurant indien", "nom": "Taj Mahal", "court": "indien", "prix": (14, 30),
        "tranche": "20–30 €", "par_semaine": 22, "repas": ["Déjeuner", "Dîner"],
        "mots": ["indi", "curry", "tandoori", "bombay", "taj", "maharaja", "delhi", "bollywood", "masala"],
        "plats": ["le butter chicken", "le cheese naan", "le biryani", "le poulet tikka masala",
                  "le dal", "l'agneau korma"],
        "desserts": ["le lassi mangue", "le gulab jamun"],
        "contexte": ["Dîner entre collègues.", "Commandé un dimanche soir."],
        "extras": {
            "qualite_cuisine": {
                "positif": ["Le cheese naan est une tuerie, bien filant.", "Épices parfaitement dosées, c'est parfumé sans être trop fort."],
                "negatif": ["Curry beaucoup trop gras et sans épices.", "Le naan était froid et caoutchouteux."]},
        },
    },
    "libanais": {
        "libelle": "Libanais", "nom": "Le Cèdre", "court": "libanais", "prix": (10, 25),
        "tranche": "10–20 €", "par_semaine": 22, "repas": ["Déjeuner", "Dîner"],
        "mots": ["liban", "falafel", "shawarma", "chawarma", "beyrouth", "cedre", "cèdre", "mezze"],
        "plats": ["le sandwich falafel", "l'assiette de mezzés", "le chawarma poulet", "le houmous",
                  "le taboulé", "les feuilles de vigne"],
        "desserts": ["les baklavas", "le mouhalabieh"],
        "contexte": ["Pause déjeuner rapide."],
        "extras": {
            "qualite_cuisine": {
                "positif": ["Falafels croustillants dehors et moelleux dedans.", "Houmous ultra crémeux, on sent que c'est fait maison."],
                "negatif": ["Falafels secs et trop frits.", "Chawarma tiède et viande caoutchouteuse."]},
        },
    },
    "restaurant": {
        "libelle": "Restaurant", "nom": "Le Petit Restaurant", "court": "restaurant", "prix": (16, 35),
        "tranche": "20–30 €", "par_semaine": 24, "repas": ["Déjeuner", "Dîner"],
        "mots": [],
        "plats": ["le plat du jour", "l'entrée", "le poisson du jour", "la viande", "le menu du midi"],
        "desserts": ["le dessert du jour", "la mousse au chocolat"],
        "contexte": [],
        "extras": {},
    },
}

PRENOMS = ["Marco", "Julie", "Karim", "Sofia", "Lucas", "Inès", "Thomas", "Léa", "Yanis", "Emma", "Mehdi", "Sarah"]

# Phrases génériques par thème et polarité. Champs : {plat} {dessert} {prix} {min_court}
# {min_long} {prenom} {n} {nom} {ville}. Formulations sans accord avec le plat.
PHRASES: dict[str, dict[str, list[str]]] = {
    "qualite_cuisine": {
        "positif": ["{Plat} : un vrai délice.", "J'ai pris {plat}, rien à redire, c'était excellent.",
                    "Des produits frais, et ça se sent.", "Mention spéciale pour {plat}, une tuerie.",
                    "Des portions généreuses et pleines de goût.", "Tout était bon, jusqu'à {dessert} en fin de repas.",
                    "Gros coup de cœur pour {plat}."],
        "negatif": ["{Plat} manquait clairement de goût.", "Les ingrédients ne semblaient pas frais.",
                    "J'ai pris {plat} : arrivé tiède et sans saveur.", "Portions ridicules et goût très moyen.",
                    "{Dessert} n'avait aucun intérêt, industriel à coup sûr.", "Franchement {plat} n'avait aucun goût."],
        "neutre": ["Pour {plat} : correct, sans plus.", "Cuisine honnête, rien d'exceptionnel."],
    },
    "attente": {
        "positif": ["Servis en moins de {min_court} minutes, impressionnant.", "Pas d'attente malgré le monde.",
                    "On n'a pas attendu, tout est arrivé très vite.", "Commande prise tout de suite et servie rapidement."],
        "negatif": ["Plus de {min_long} minutes d'attente pour être servis.", "On a attendu une éternité avant de pouvoir commander.",
                    "{min_long} minutes pour recevoir notre commande, c'est beaucoup trop.",
                    "Une attente interminable, même un mardi soir.", "Il a fallu relancer deux fois pour enfin être servis."],
        "neutre": ["Un peu d'attente, rien d'anormal pour un samedi soir."],
    },
    "service_accueil": {
        "positif": ["Le personnel est adorable et souriant.", "Accueil chaleureux, on est aux petits soins.",
                    "Équipe très sympathique et de bon conseil.", "Merci à {prenom} pour sa gentillesse !",
                    "Le gérant est super sympa, il prend le temps de discuter."],
        "negatif": ["Personnel désagréable, limite méprisant.", "Accueil glacial, même pas un bonjour.",
                    "Le personnel semblait débordé et pas aimable du tout.", "On nous a parlé sèchement du début à la fin.",
                    "Le caissier regardait son téléphone pendant qu'on attendait."],
        "neutre": ["Service correct, sans plus."],
    },
    "prix": {
        "positif": ["Très bon rapport qualité-prix.", "Les prix sont raisonnables pour {ville}.",
                    "{prix} € pour un repas complet, c'est donné pour cette qualité.", "L'addition est très correcte."],
        "negatif": ["{prix_haut} € pour ça, c'est du vol.", "Beaucoup trop cher pour ce que c'est.",
                    "Les prix ont encore augmenté, ça ne vaut plus le coup.", "Addition salée : {prix_haut} € par personne."],
        "neutre": ["Prix dans la moyenne du quartier."],
    },
    "hygiene": {
        "positif": ["Salle et toilettes impeccables.", "Tout est très propre, ça fait plaisir."],
        "negatif": ["Tables collantes et toilettes sales.", "Propreté douteuse, un cheveu dans l'assiette.",
                    "La salle n'était pas propre du tout, poubelles qui débordent."],
    },
    "cadre_ambiance": {
        "positif": ["Cadre très agréable et déco soignée.", "Super ambiance, la musique est sympa.",
                    "La terrasse est très agréable aux beaux jours.", "Le lieu est cosy, on s'y sent bien."],
        "negatif": ["Beaucoup trop de bruit, impossible de discuter.", "Salle bondée, on était serrés comme des sardines.",
                    "Déco vieillotte et chaises inconfortables.", "Aucune place pour s'asseoir à l'intérieur."],
        "neutre": ["Cadre simple, sans fioritures."],
    },
    "regularite": {
        "positif": ["Toujours aussi bon, c'est ma {n}e visite et je ne suis jamais déçu.",
                    "Fidèle depuis des années, la qualité ne bouge pas."],
        "negatif": ["Ce n'est plus comme avant, la qualité a nettement baissé.",
                    "Habitué depuis longtemps, mais cette fois c'était bien moins bon que d'habitude."],
    },
    "emporter": {
        "positif": ["Commande à emporter prête à l'heure et bien emballée.", "Parfait en livraison, tout est arrivé chaud."],
        "negatif": ["Commande à emporter oubliée, il a fallu attendre 20 minutes de plus.",
                    "Livraison arrivée froide et emballage renversé."],
    },
}

# Avis de touristes (anglais) : thèmes les plus courants seulement.
PHRASES_EN: dict[str, dict[str, list[str]]] = {
    "qualite_cuisine": {"positif": ["The food was amazing, really tasty.", "Best {court} I had in {ville}!"],
                        "negatif": ["The food was bland and not fresh.", "Honestly the food was really disappointing."]},
    "attente": {"positif": ["Super quick service."], "negatif": ["We waited almost an hour for our food."]},
    "service_accueil": {"positif": ["Staff were super friendly."], "negatif": ["The staff was rude and unwelcoming."]},
    "prix": {"positif": ["Great value for money."], "negatif": ["Way too expensive for what you get."]},
}
OUVERTURES_EN = {"joie": ["Loved it!"], "satisfaction": ["Nice place."], "deception": ["Disappointing."],
                 "frustration": ["Annoying experience."], "colere": ["Avoid!"], "neutre": [""]}

OUVERTURES = {
    "joie": ["Coup de cœur !", "Incroyable 😍", "Meilleur {court} de {ville}, sans hésiter !", "Quelle belle découverte !",
             "On s'est régalés !", "Je valide à 200 % !"],
    "satisfaction": ["Bonne adresse.", "Bonne expérience chez {nom}.", "Très correct.", "Rien à redire.", "Sympa."],
    "neutre": ["Passé manger un midi.", "Avis honnête :", "Première fois chez {nom}.", ""],
    "deception": ["Déçu…", "Bof bof.", "Je m'attendais à mieux de la part de {nom}.", "Petite déception cette fois."],
    "frustration": ["Franchement agaçant.", "Sérieusement…", "Ça devient pénible.", "Expérience pénible chez {nom}."],
    "colere": ["À FUIR !!!", "Inadmissible.", "Honteux.", "La pire expérience chez {nom}.", "Scandaleux !"],
}
CONCLUSIONS = {
    "joie": ["Je recommande à 100 % !", "On reviendra c'est sûr !", "Merci {nom} !", "Foncez !", "Bravo !"],
    "satisfaction": ["Je recommande.", "On reviendra.", "Bonne adresse à {ville}.", "Une adresse à garder."],
    "neutre": ["Sans plus.", "À voir.", ""],
    "deception": ["Pas sûr de revenir.", "Dommage.", "Peut mieux faire.", "Bof."],
    "frustration": ["Il faut revoir l'organisation.", "Pas normal pour une enseigne comme {nom}.",
                    "Je ne comprends pas qu'on en soit encore là."],
    "colere": ["Plus jamais !", "Fuyez !", "Je déconseille fortement.", "Zéro étoile si je pouvais."],
}
COURTS = {
    "POSITIF": [("Top !", "joie"), ("Trop bon 🔥", "joie"), ("Meilleur {court} du coin !", "joie"),
                ("Très bien, rien à dire.", "satisfaction"), ("Parfait comme d'habitude 👌", "satisfaction"),
                ("Bon {court}, je recommande.", "satisfaction")],
    "NEGATIF": [("Nul.", "colere"), ("Décevant.", "deception"), ("À éviter.", "colere"), ("Bof, pas terrible.", "deception")],
    "NEUTRE": [("Correct.", "neutre"), ("Ça dépanne.", "neutre"), ("Classique.", "neutre")],
}
CONTEXTES = ["Venu un samedi soir avec des amis.", "Passé le midi entre collègues.", "Testé hier soir avec ma copine.",
             "Venu en famille un dimanche.", "Première fois que je viens.", "Découvert grâce à un ami."]
EMOJIS = {"joie": ["😍", "🔥", "😋", "👌", "🤩"], "satisfaction": ["👍", "🙂", "👌"], "neutre": ["🤷"],
          "deception": ["😕", "😞"], "frustration": ["🙄", "😤"], "colere": ["😡", "🤬", "👎"]}

# Fréquence d'apparition des thèmes dans un avis.
POIDS_THEMES = {"qualite_cuisine": 0.55, "service_accueil": 0.28, "attente": 0.22, "prix": 0.2,
                "cadre_ambiance": 0.16, "hygiene": 0.06, "regularite": 0.06, "emporter": 0.07}


def _sans_accents(s: str) -> str:
    s = unicodedata.normalize("NFD", s)
    return unicodedata.normalize("NFC", "".join(c for c in s if unicodedata.category(c) != "Mn"))


def ident(nom: str) -> str:
    """« Pizzeria Bella Napoli » → « pizzeria-bella-napoli »."""
    return re.sub(r"[^a-z0-9]+", "-", _sans_accents(nom.lower())).strip("-") or "restaurant"


def detecter_type(nom: str) -> str:
    """Type de cuisine d'après le nom : « O'Tacos » → tacos, « Chez Luigi Pizza » → pizzeria."""
    n = " " + _sans_accents(nom.lower()) + " "
    for type_resto, vocab in TYPES.items():
        if any(_sans_accents(m) in n for m in vocab["mots"]):
            return type_resto
    return "restaurant"


def profil(rng: random.Random, nb_semaines: int) -> dict:
    """Qualité de base par thème (probabilité d'un avis positif), plus un épisode :
    un thème se dégrade pendant quelques semaines, puis se rétablit."""
    base = {t: rng.uniform(0.62, 0.88) for t in POIDS_THEMES}
    for t in rng.sample(list(POIDS_THEMES), 2):  # deux points faibles
        base[t] = rng.uniform(0.3, 0.5)
    theme_episode = rng.choice(["attente", "service_accueil", "qualite_cuisine", "prix"])
    debut = rng.randint(nb_semaines // 3, max(nb_semaines // 3, nb_semaines - 8))
    return {"base": base, "episode": {"theme": theme_episode, "debut": debut,
                                      "fin": debut + rng.randint(4, 6), "baisse": 0.4}}


def _proba_positive(p: dict, theme: str, semaine: int) -> float:
    e = p["episode"]
    q = p["base"][theme]
    if e["theme"] == theme and e["debut"] <= semaine < e["fin"]:
        q -= e["baisse"]
    return min(0.95, max(0.05, q))


def _remplir(phrase: str, vocab: dict, ctx: dict, rng: random.Random) -> str:
    plat, dessert = rng.choice(vocab["plats"]), rng.choice(vocab["desserts"])
    valeurs = {"plat": plat, "Plat": plat[0].upper() + plat[1:], "dessert": dessert,
               "Dessert": dessert[0].upper() + dessert[1:], "prix": rng.randint(*vocab["prix"]),
               "prix_haut": rng.randint((vocab["prix"][0] + 2 * vocab["prix"][1]) // 3, vocab["prix"][1] + 3),
               "min_court": rng.choice([5, 8, 10, 12]), "min_long": rng.choice([30, 40, 45, 50, 60]),
               "prenom": rng.choice(PRENOMS), "n": rng.randint(3, 20), "court": vocab["court"], **ctx}
    return phrase.format(**valeurs)


def _phrases_theme(vocab: dict, theme: str, polarite: str) -> list[str]:
    generiques = PHRASES[theme].get(polarite, [])
    propres = vocab["extras"].get(theme, {}).get(polarite, [])
    return propres * 2 + generiques  # les phrases du type de cuisine reviennent plus souvent


def _humeur(sentiment: str, polarites: dict[str, str], rng: random.Random) -> str:
    if sentiment == "POSITIF":
        return "joie" if rng.random() < 0.45 else "satisfaction"
    if sentiment == "NEUTRE":
        return "neutre"
    negatifs = [t for t, p in polarites.items() if p == "negatif"]
    if sentiment == "NEGATIF":
        if len(negatifs) >= 2 or rng.random() < 0.25:
            return "colere"
        if {"attente", "service_accueil", "emporter"} & set(negatifs):
            return "frustration"
        return "deception"
    return rng.choices(["deception", "satisfaction", "frustration"], [0.5, 0.35, 0.15])[0]


def _note(sentiment: str, humeur: str, rng: random.Random) -> int:
    if sentiment == "POSITIF":
        return 5 if humeur == "joie" or rng.random() < 0.5 else 4
    if sentiment == "NEGATIF":
        return 1 if humeur == "colere" or rng.random() < 0.5 else 2
    if sentiment == "NEUTRE":
        return rng.choice([3, 3, 4])
    return rng.choice([2, 3, 3, 3, 4])


def _note_detail(polarite: str | None, note: int, rng: random.Random) -> int:
    if polarite == "positif":
        return rng.choice([4, 5, 5])
    if polarite == "negatif":
        return rng.choice([1, 2, 2])
    return max(1, min(5, note + rng.choice([-1, 0, 0, 1])))


def _bloc_google(vocab: dict, polarites: dict, note: int, rng: random.Random) -> str:
    """Bloc de fin d'avis Google Maps : repas, prix par personne, notes détaillées."""
    lignes = [f"Repas : {rng.choice(vocab['repas'])}", f"Prix par personne : {vocab['tranche']}",
              f"Nourriture : {_note_detail(polarites.get('qualite_cuisine'), note, rng)}",
              f"Service : {_note_detail(polarites.get('service_accueil'), note, rng)}",
              f"Ambiance : {_note_detail(polarites.get('cadre_ambiance'), note, rng)}"]
    return "\n".join(lignes)


def _styliser(texte: str, humeur: str, rng: random.Random) -> str:
    """Le ton des vrais avis : familier ou soigné, emojis, sans accents, colère en capitales."""
    r = rng.random()
    if r < 0.28:  # familier : minuscule au début, sans point final
        if not texte.split(" ", 1)[0][1:].isupper():  # « À FUIR » reste en capitales
            texte = texte[0].lower() + texte[1:]
        texte = texte.rstrip(".")
        if rng.random() < 0.3:
            texte = "franchement " + texte
    if rng.random() < 0.3 and texte[-1].isascii():  # pas d'emoji en double
        texte = f"{texte} {rng.choice(EMOJIS[humeur])}"
    if humeur in ("joie", "colere") and rng.random() < 0.25:
        texte = texte.replace(" !", " !!!", 1)
    if rng.random() < 0.08:  # clavier sans accents
        texte = _sans_accents(texte)
    return texte


def un_avis(rng: random.Random, vocab: dict, p: dict, semaine: int, ctx: dict) -> dict:
    """Un avis : texte + étiquette de vérité (sentiment, humeur, thèmes)."""
    if rng.random() < 0.12:  # avis très court, sans thème
        sentiment = rng.choices(["POSITIF", "NEGATIF", "NEUTRE"], [0.7, 0.2, 0.1])[0]
        modele, humeur = rng.choice(COURTS[sentiment])
        texte = _styliser(_remplir(modele, vocab, ctx, rng), humeur, rng)
        return {"texte": texte, "note": _note(sentiment, humeur, rng), "langue": "fr",
                "etiquette": {"sentiment": sentiment, "humeur": humeur, "themes": {}}}

    anglais = rng.random() < 0.06
    poids = {t: w for t, w in POIDS_THEMES.items() if not anglais or t in PHRASES_EN}
    nb = rng.choices([1, 2, 3, 4], [0.3, 0.42, 0.2, 0.08])[0]
    themes = []
    candidats = list(poids)
    while len(themes) < min(nb, len(candidats) + len(themes)) and candidats:
        t = rng.choices(candidats, [poids[c] for c in candidats])[0]
        themes.append(t)
        candidats.remove(t)

    neutre = not anglais and rng.random() < 0.07
    polarites: dict[str, str] = {}
    for t in themes:
        if neutre and "neutre" in PHRASES[t]:
            polarites[t] = "neutre"
        elif polarites and rng.random() < 0.7:  # un avis garde le plus souvent un seul ton
            polarites[t] = next(iter(polarites.values()))
            if polarites[t] == "neutre":
                polarites[t] = "positif"
        else:
            polarites[t] = "positif" if rng.random() < _proba_positive(p, t, semaine) else "negatif"
    valeurs = set(polarites.values())
    if "positif" in valeurs and "negatif" in valeurs:
        sentiment = "MIXTE"
    elif "negatif" in valeurs:
        sentiment = "NEGATIF"
    elif "positif" in valeurs:
        sentiment = "POSITIF"
    else:
        sentiment = "NEUTRE"
    humeur = _humeur(sentiment, polarites, rng)
    note = _note(sentiment, humeur, rng)

    if anglais:
        phrases = [_remplir(rng.choice(PHRASES_EN[t][polarites[t]]), vocab, ctx, rng) for t in themes]
        texte = " ".join(x for x in [rng.choice(OUVERTURES_EN[humeur]), *phrases] if x)
        return {"texte": texte, "note": note, "langue": "en",
                "etiquette": {"sentiment": sentiment, "humeur": humeur, "themes": polarites}}

    phrases = [_remplir(rng.choice(_phrases_theme(vocab, t, polarites[t])), vocab, ctx, rng) for t in themes]
    if sentiment == "MIXTE":  # le positif d'abord, puis « mais » le négatif
        pos = [ph for ph, t in zip(phrases, themes, strict=True) if polarites[t] == "positif"]
        neg = [ph for ph, t in zip(phrases, themes, strict=True) if polarites[t] != "positif"]
        neg[0] = rng.choice(["Par contre, ", "Mais ", "En revanche, ", "Seul bémol : "]) + neg[0][0].lower() + neg[0][1:]
        phrases = pos + neg
    else:
        rng.shuffle(phrases)
    morceaux = []
    if rng.random() < 0.3:
        morceaux.append(rng.choice(CONTEXTES + vocab["contexte"]))
    if rng.random() < 0.5:
        morceaux.append(_remplir(rng.choice(OUVERTURES[humeur]), vocab, ctx, rng))
    morceaux += phrases
    if rng.random() < 0.55:
        morceaux.append(_remplir(rng.choice(CONCLUSIONS[humeur]), vocab, ctx, rng))
    texte = _styliser(" ".join(m for m in morceaux if m), humeur, rng)
    if rng.random() < 0.18:
        texte += "\n\n" + _bloc_google(vocab, polarites, note, rng)
    return {"texte": texte, "note": note, "langue": "fr",
            "etiquette": {"sentiment": sentiment, "humeur": humeur, "themes": polarites}}


def generer(type_resto: str = "auto", nom: str | None = None, nb_semaines: int = 26,
            avis_par_semaine: float | None = None, fin: date | None = None,
            graine: int | None = None, etablissement_id: str | None = None,
            ville: str = "Paris") -> tuple[dict, list[dict]]:
    """→ (fiche établissement, avis triés par date). `type_resto="auto"` : d'après le nom."""
    if type_resto == "auto":
        type_resto = detecter_type(nom or "")
    if type_resto not in TYPES:
        raise ValueError(f"type inconnu : {type_resto} (types : auto, {', '.join(TYPES)})")
    vocab = TYPES[type_resto]
    nom = nom or vocab["nom"]
    etab = etablissement_id or ident(nom)
    rng = random.Random(graine if graine is not None else f"{etab}-{ville}")
    p = profil(rng, nb_semaines)
    par_semaine = avis_par_semaine or vocab["par_semaine"]
    ctx = {"nom": nom, "ville": ville}
    fin = fin or date.today()
    lundi_fin = fin - timedelta(days=fin.weekday())
    lot = secrets.token_hex(2) if graine is None else f"{graine:04x}"[-4:]  # ids uniques par génération
    avis = []
    for s in range(nb_semaines):
        lundi = lundi_fin - timedelta(weeks=nb_semaines - 1 - s)
        # Poisson approché (Knuth), plus d'avis le week-end
        nb, seuil, prod = 0, math.exp(-par_semaine), rng.random()
        while prod > seuil:
            nb += 1
            prod *= rng.random()
        for _ in range(nb):
            jour = lundi + timedelta(days=rng.choices(range(7), [1, 1, 1.2, 1.3, 1.8, 2.4, 2])[0])
            if jour > fin:
                continue
            a = un_avis(rng, vocab, p, s, ctx)
            avis.append({
                "review_id": f"demo-{etab}-{lot}-{len(avis) + 1:05d}", "etablissement_id": etab,
                "metier": "restaurant", "texte": a["texte"], "note": a["note"], "langue": a["langue"],
                "date_avis": jour.isoformat(), "source": "Démo", "etiquette": a["etiquette"],
                "source_etiquette": "generateur",
            })
    avis.sort(key=lambda a: a["date_avis"])
    fiche = {"etablissement_id": etab, "nom": nom, "metier": "restaurant", "ville": ville,
             "type": type_resto, "type_libelle": vocab["libelle"], "synthetique": True,
             "profil": {"episode": p["episode"],
                        "points_faibles": sorted(p["base"], key=p["base"].get)[:2]}}
    return fiche, avis


def ecrire(fiche: dict, avis: list[dict], dossier: str | Path) -> Path:
    """data/demo/etablissements/<id>/{fiche.json, avis.jsonl}"""
    d = Path(dossier) / fiche["etablissement_id"]
    d.mkdir(parents=True, exist_ok=True)
    (d / "fiche.json").write_text(json.dumps(fiche, ensure_ascii=False, indent=1), encoding="utf-8")
    with open(d / "avis.jsonl", "w", encoding="utf-8") as f:
        for a in avis:
            f.write(json.dumps(a, ensure_ascii=False) + "\n")
    return d
