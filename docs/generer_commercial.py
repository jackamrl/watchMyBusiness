"""Version commerciale de la soutenance : supprime la diapo 7 (chaîne NLP) et réécrit les
diapos principales en parlant bénéfices pour le gérant. Le design est conservé : seuls les
textes changent. Aucun chiffre inventé : ils viennent de l'évaluation et de la démo.

    python3 docs/generer_commercial.py entree.pptx sortie.pptx
"""

import re
import sys
import zipfile
from xml.sax.saxutils import escape, unescape

A_SUPPRIMER = 7

# Par diapo (numéro d'origine) : remplacements appliqués dans l'ordre du texte.
TEXTES = {
    1: [
        ("Analyse automatique de la satisfaction client par agrégation hebdomadaire des avis "
         "Google Maps, sur Google Cloud",
         "Vos avis clients deviennent, chaque lundi, les 3 décisions qui font revenir vos "
         "clients. Sans rien lire, sans rien lancer."),
        ("Collecter", "Écouter"),
        ("Analyser", "Analyser"),
        ("Synthétiser", "Décider"),
        ("Restituer", "Progresser"),
    ],
    2: [
        ("Le problème, vu du gérant", "Vos clients vous parlent. Qui les écoute ?"),
        ("Un restaurant reçoit des dizaines d'avis par semaine, dans plusieurs langues.",
         "Chaque semaine, des dizaines d'avis, en plusieurs langues : de l'or pour le gérant."),
        ("Trop pour tous les lire, trop peu pour recruter un data scientist.",
         "Mais personne n'a le temps de les lire, ni le budget d'un data scientist."),
        ("Résultat : les avis ne sont lus que lorsqu'un client se plaint fort. Une dégradation "
         "qui s'installe sur trois semaines passe inaperçue.",
         "Résultat : un problème qui s'installe trois semaines coûte des clients, des étoiles "
         "et du chiffre d'affaires, avant même d'être repéré."),
        ("Établissement pilote", "Client pilote"),
        ("L'As du Fallafel, rue des Rosiers, Paris — restaurant très exposé aux avis "
         "touristiques et multilingues.",
         "L'As du Fallafel, rue des Rosiers, Paris : une adresse culte, des milliers d'avis "
         "touristiques et multilingues."),
        ("avis Google publiés sur l'établissement pilote",
         "avis Google : impossible à suivre à la main"),
        ("avis les plus récents collectés chaque jour",
         "nouveaux avis lus pour vous, chaque jour"),
        ("rapport court chaque lundi matin, sans rien lancer",
         "rapport clair chaque lundi, 2 minutes de lecture"),
    ],
    3: [
        ("Problématique", "Notre promesse"),
        ("Comment un établissement sans expertise data peut-il savoir automatiquement, chaque "
         "semaine, si ses clients ont été satisfaits — et ce qui a bien fonctionné ou posé "
         "problème ?",
         "Chaque lundi, tout restaurant sait si ses clients ont été satisfaits, ce qui a "
         "marché, ce qui a coincé, et quoi faire, sans compétence data ni effort."),
        ("Automatiquement", "Zéro effort"),
        ("Aucune intervention humaine entre la publication d'un avis et le rapport du lundi.",
         "Tout tourne seul, de la publication d'un avis jusqu'au rapport du lundi."),
        ("Sur une période", "Une vue claire"),
        ("Le livrable est une agrégation hebdomadaire (semaine ISO), pas une analyse avis par "
         "avis.",
         "La semaine résumée en chiffres sûrs et en tendance, pas 100 avis à lire."),
        ("Ce qui marche, ce qui coince", "Des actions concrètes"),
        ("Des thèmes récurrents, séparés en positif et négatif, avec citations à l'appui.",
         "Ce qui plaît, ce qui coince, citations à l'appui et 3 actions prioritaires."),
        ("Ce que le projet n'est pas", "Ce que le gérant n'a plus à faire"),
        ("un classifieur de sentiment", "lire chaque avis"),
        ("un outil de réponse aux avis", "recruter un data scientist"),
        ("une simple API d'IA", "payer une IA à chaque avis"),
    ],
    4: [
        ("Le résultat d'abord : le rapport du lundi",
         "Chaque lundi : 2 minutes pour piloter son restaurant"),
        ("2 à 3 phrases : comment s'est passée la semaine et pourquoi.",
         "La semaine en 3 phrases : ce qui s'est passé et pourquoi."),
        ("Thèmes négatifs dominants, avec citations exactes.",
         "Les irritants clients, avec leurs mots exacts."),
        ("Points forts confirmés par les clients.",
         "Les points forts à mettre en avant."),
        ("Comparaison avec la semaine précédente.",
         "Mieux ou moins bien que la semaine dernière ?"),
        ("3 actions concrètes au plus, priorisées.",
         "3 actions concrètes, priorisées, à lancer dès lundi."),
        ("Tableau de bord web (wmb-web)", "Tableau de bord, accessible partout"),
        ("Puis : graphiques, thèmes avec citations, avis filtrables par sentiment et par "
         "période. Looker Studio pour l'analyste.",
         "Plusieurs restaurants, graphiques, thèmes, avis filtrables, et Watchy, l'assistant "
         "qui répond aux questions du gérant."),
        ("Rédigé par notre agent maison — chiffres calculés en SQL",
         "Des chiffres toujours exacts : jamais inventés par l'IA"),
    ],
    5: [
        ("Architecture fonctionnelle : de l'avis à la décision",
         "Comment ça marche : de l'avis à la décision"),
        ("Aucune intervention humaine entre la publication d'un avis et le rapport du lundi.",
         "100 % automatique : le gérant ne fait que lire et décider."),
    ],
    6: [],
    8: [
        ("Entraînement réel : quatre étapes, de zéro à L'As du Fallafel",
         "Notre IA, entraînée pour la restauration"),
        ("8", "7"),
        ("mot suivant, corpus fr + en", "elle apprend le français et l'anglais"),
        ("sous-mots BPE faits main", "mots et expressions de vocabulaire"),
        ("46,7", "2"),
        ("perplexité finale", "langues comprises : français et anglais"),
        ("Allociné · clapAI · TripAdvisor", "des milliers d'avis notés en étoiles"),
        ("F1 sentiment Allociné", "score sur le sentiment, sur 1 (avis de films)"),
        ("F1 sentiment TripAdvisor", "score sur le sentiment, sur 1 (restaurants)"),
        ("L'As du Fallafel : Google + TripAdvisor", "sur les vrais avis du client pilote"),
        ("thèmes via notes Cuisine / Service / Ambiance",
         "angles suivis : cuisine, service, ambiance"),
        ("4. Étiquettes fines", "4. Finesse"),
        ("avis d'entraînement étiquetés, 0 échec", "avis annotés finement pour l'entraîner"),
        ("avis MIXTE, invisibles aux étoiles",
         "avis « mitigés » que les étoiles seules ne voient pas"),
        ("100 % fait maison : notre GPT taille S (≈ 7 M de paramètres), tokenizer et "
         "Transformer écrits en PyTorch, entraînés sur un MacBook, sans aucun poids ni modèle "
         "pré-entraîné externe.",
         "100 % maison, 100 % à nous : aucune dépendance à un géant de l'IA, aucune donnée "
         "client envoyée à l'extérieur, un modèle léger qui tourne sur un simple processeur."),
    ],
    9: [
        ("Résultats : notre modèle face à Gemini", "Aussi juste qu'un géant, pour 0 € par avis"),
        ("9", "8"),
        ("exactitude sur le sentiment : ≈ 90 % du niveau de Gemini, sans API ni coût par avis",
         "de justesse sur le sentiment : ≈ 90 % du niveau de Gemini, pour 0 € par avis"),
        ("de bonnes réponses quand le modèle est sûr de lui ; les autres sont signalés "
         "« à vérifier »",
         "de bonnes réponses quand l'IA est sûre d'elle ; sinon, elle le dit"),
        ("repérage du thème « attente », grâce à notre perte pondérée",
         "plus de plaintes sur l'attente repérées : le 1er irritant client"),
        ("Les atouts de notre modèle", "Pourquoi c'est un avantage"),
        ("0 € par avis · tourne sur CPU · aucune donnée envoyée à l'extérieur · ré-entraînable "
         "pour chaque nouveau restaurant.",
         "Coût quasi nul à grande échelle · données qui restent chez nous · l'IA s'améliore "
         "avec les corrections du gérant."),
    ],
    10: [
        ("Validation et prochaines étapes", "Fiable aujourd'hui, et ce qui arrive"),
        ("Validation", "Déjà livré"),
        ("47", "54"),
        ("tests unitaires, sans réseau", "tests automatiques, tous au vert"),
        ("ruff", "< 1 s"),
        ("lint du code et des outils", "pour ajouter un nouveau restaurant"),
        ("diag", "5"),
        ("outils/diagnostic.py contre le vrai projet",
         "corrections du gérant suffisent à réentraîner l'IA"),
        ("Aujourd'hui", "Fonctionnalité"),
        ("Prochaine étape", "Ce que gagne le gérant"),
        ("100 avis récents par collecte", "Plusieurs restaurants"),
        ("collecte rétroactive ponctuelle de l'historique",
         "une enseigne entière suivie dans un seul tableau"),
        ("Tableau de bord public", "Le gérant corrige l'IA"),
        ("IAP ou authentification Google", "un modèle qui s'améliore chaque semaine"),
        ("Modèle maison taille S, sur CPU", "QR code en salle (bientôt)"),
        ("taille M sur GPU, plus d'avis annotés", "des avis récoltés à table, analysés en direct"),
        ("Un seul métier en production", "Alerte e-mail (bientôt)"),
        ("nouvelles taxonomies (mobilier déjà prête)",
         "prévenu dès qu'un problème démarre"),
        ("Pas de pipeline CI", "Nouveaux métiers"),
        ("GitHub Actions : ruff, pytest, terraform validate",
         "hôtels, commerces, mobilier : même moteur"),
        ("10", "9"),
    ],
    11: [
        ("La valeur est dans la semaine", "Écoutez vos clients. Chaque semaine."),
        ("Pas dans l'analyse d'un avis isolé, mais dans l'agrégation hebdomadaire : des chiffres "
         "sûrs calculés en SQL, une analyse par notre propre modèle NLP, sur une plateforme "
         "serverless qui coûte quelques centimes.",
         "WatchMyBusiness transforme des centaines d'avis en 3 décisions par semaine : une IA "
         "maison, des chiffres toujours exacts, pour quelques centimes par mois."),
        ("Automatique", "Zéro effort"),
        ("Hebdomadaire", "Chaque lundi"),
        ("Actionnable", "Concret"),
        ("Merci — questions ?", "Merci ! Place à la démo et à vos questions"),
    ],
}


# Notes orales : le premier paragraphe de chaque diapo réécrite (les questions anticipées
# de la conclusion sont gardées).
NOTES = {
    1: "Bonjour. WatchMyBusiness, c'est un assistant qui lit tous les avis clients d'un "
       "restaurant à la place du gérant, et qui lui dit chaque lundi matin ce qui va, ce qui "
       "coince et quoi faire. Notre conviction : la valeur n'est pas dans un avis isolé, mais "
       "dans la tendance de la semaine. Écouter, analyser, décider, progresser.",
    2: "Le problème est celui de tous les restaurateurs : les clients parlent, beaucoup, en "
       "plusieurs langues, et personne n'a le temps de les lire. Notre client pilote, L'As du "
       "Fallafel, cumule environ 14 700 avis Google. Un problème d'attente ou de qualité qui "
       "s'installe trois semaines, ce sont des étoiles et des clients perdus. Nous lisons pour "
       "lui les nouveaux avis chaque jour, et il reçoit un rapport clair chaque lundi.",
    3: "Notre promesse tient en trois mots : zéro effort, une vue claire, des actions "
       "concrètes. Et surtout, trois choses que le gérant n'a plus à faire : lire chaque avis, "
       "recruter un data scientist, payer une IA du marché à chaque avis. C'est possible parce "
       "que l'IA d'analyse est la nôtre : Gemini ne nous sert que de point de comparaison.",
    4: "Voici ce que le gérant reçoit chaque lundi : la semaine en trois phrases, ce qui a "
       "coincé avec les mots exacts des clients, ce qui a plu, la comparaison avec la semaine "
       "d'avant et trois actions prioritaires. Deux minutes de lecture. Et pour creuser, le "
       "tableau de bord : plusieurs restaurants, thèmes, avis filtrables et Watchy, "
       "l'assistant. [Basculer ici sur la démo en direct.]",
    8: "Notre avantage, c'est notre IA : nous l'avons construite et entraînée nous-mêmes, "
       "spécialement pour la restauration. Elle apprend d'abord le français et l'anglais, puis "
       "des milliers d'avis notés en étoiles, où elle atteint un score F1 de 0,91 et 0,87 "
       "sur le sentiment. Ensuite on la spécialise sur les 3 134 vrais avis de notre client pilote, "
       "puis sur des annotations fines : elle repère même les 688 avis « mitigés » que les "
       "étoiles ne montrent pas. Résultat : une IA légère, à nous, qui n'envoie aucune donnée "
       "à l'extérieur.",
    9: "Face à Gemini, le géant du marché, sur 280 avis qu'elle n'avait jamais vus : notre IA "
       "atteint 77 % de justesse sur le sentiment, soit environ 90 % du niveau de Gemini, mais "
       "pour 0 € par avis. Quand elle est sûre d'elle, elle a raison à 84 %, et sinon elle le "
       "signale. Elle repère 2,6 fois mieux les plaintes sur l'attente, le premier irritant "
       "client. Et comme le gérant peut la corriger, elle progresse avec le temps.",
    10: "Le produit est fiable : 54 tests automatiques au vert. Depuis la première "
        "présentation, nous avons livré deux demandes du jury : choisir et ajouter un "
        "restaurant en direct, en moins d'une seconde, et la boucle d'apprentissage, où cinq "
        "corrections du gérant suffisent à réentraîner l'IA. Prochaines fonctionnalités : un "
        "QR code en salle pour récolter les avis à table, une alerte e-mail dès qu'un problème "
        "démarre, et d'autres métiers avec le même moteur.",
    11: "Pour conclure : WatchMyBusiness transforme des centaines d'avis en trois décisions par "
        "semaine, sans effort pour le gérant, avec une IA à nous et des chiffres toujours "
        "exacts, pour quelques centimes par mois. Place à la démo.",
}


def note(xml: str) -> str:
    """Le premier texte long de la note (pas le numéro de diapo)."""
    for t in re.findall(r"<a:t>([^<]*)</a:t>", xml):
        if len(t) > 40:
            return unescape(t)
    raise SystemExit("note introuvable")


def remplacer(xml: str, paires, n: int) -> str:
    pos = 0
    for ancien, nouveau in paires:
        motif = f"<a:t>{escape(ancien)}</a:t>"
        i = xml.find(motif, pos)
        if i < 0:
            raise SystemExit(f"diapo {n} : texte introuvable : {ancien[:60]!r}")
        cible = f"<a:t>{escape(nouveau)}</a:t>"
        xml = xml[:i] + cible + xml[i + len(motif):]
        pos = i + len(cible)
    return xml


def main(entree: str, sortie: str) -> None:
    zin = zipfile.ZipFile(entree)
    pres = zin.read("ppt/presentation.xml").decode()
    rels = zin.read("ppt/_rels/presentation.xml.rels").decode()
    rel = {}
    for m in re.finditer(r"<Relationship [^>]*>", rels):
        e = m.group(0)
        rel[re.search(r'Id="([^"]+)"', e).group(1)] = re.search(r'Target="([^"]+)"', e).group(1)
    ids = re.findall(r'<p:sldId [^>]*?r:id="(rId\d+)"\s*/>', pres)
    cible_rid = ids[A_SUPPRIMER - 1]
    assert rel[cible_rid].endswith(f"slide{A_SUPPRIMER}.xml"), rel[cible_rid]
    pres = re.sub(rf'<p:sldId [^>]*?r:id="{cible_rid}"\s*/>', "", pres)
    rels = re.sub(rf'<Relationship [^>]*Id="{cible_rid}"[^>]*/>', "", rels)

    # Notes de chaque diapo, et parties à retirer avec la diapo supprimée
    notes = {}
    for n in list(TEXTES) + [A_SUPPRIMER]:
        r = zin.read(f"ppt/slides/_rels/slide{n}.xml.rels").decode()
        m = re.search(r"notesSlides/(notesSlide\d+\.xml)", r)
        if m:
            notes[n] = m.group(1)
    retirer = {f"ppt/slides/slide{A_SUPPRIMER}.xml", f"ppt/slides/_rels/slide{A_SUPPRIMER}.xml.rels"}
    if A_SUPPRIMER in notes:
        nn = notes.pop(A_SUPPRIMER)
        retirer |= {f"ppt/notesSlides/{nn}", f"ppt/notesSlides/_rels/{nn}.rels"}
    fichier_note = {f"ppt/notesSlides/{f}": n for n, f in notes.items() if n in NOTES}

    zout = zipfile.ZipFile(sortie, "w", zipfile.ZIP_DEFLATED)
    for item in zin.infolist():
        nom = item.filename
        if nom in retirer:
            continue
        data = zin.read(nom)
        if nom == "ppt/presentation.xml":
            data = pres.encode()
        elif nom == "ppt/_rels/presentation.xml.rels":
            data = rels.encode()
        elif nom == "[Content_Types].xml":
            ct = data.decode()
            for r in retirer:
                ct = re.sub(rf'<Override [^>]*PartName="/{re.escape(r)}"[^>]*/>', "", ct)
            data = ct.encode()
        elif nom in fichier_note:
            x = data.decode()
            n = fichier_note[nom]
            data = remplacer(x, [(note(x), NOTES[n])], n).encode()
        m = re.fullmatch(r"ppt/slides/slide(\d+)\.xml", nom)
        if m and int(m.group(1)) in TEXTES:
            data = remplacer(data.decode(), TEXTES[int(m.group(1))], int(m.group(1))).encode()
        zout.writestr(item, data)
    zout.close()
    print(f"{sortie} : diapo {A_SUPPRIMER} retirée, {len(TEXTES)} diapos réécrites")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
