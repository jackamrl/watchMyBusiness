"""Questions de gérant pour entraîner la compréhension de Watchy.

Chaque gabarit produit des questions étiquetées (intention, thème, polarité, période).
Les gabarits sont COMPOSÉS : {cl} (clients, les gens, la clientèle…), {av} (avis,
commentaires, retours…), {t} (un thème, sous l'un de ses synonymes), {p} (cette semaine,
la semaine dernière…), {pol} (négatifs, mauvais, positifs…). S'y ajoutent : préfixes,
politesse, minuscules, accents oubliés, fautes de frappe, un peu d'anglais.

Découpage honnête : 1 gabarit sur 5 de chaque intention ne sert QU'au test. On mesure
la compréhension de formulations jamais vues, pas leur mémorisation.
`QUESTIONS_REELLES` est un second test, écrit à la main, sans gabarit ni synonymes.
"""

from __future__ import annotations

import random
import unicodedata

from watchmybusiness.nlp.intention import INTENTIONS, POLARITES, THEMES

SYN_THEMES = {
    "attente": ["l'attente", "le temps d'attente", "la file d'attente", "la queue", "les délais",
                "la rapidité", "le temps pour être servi", "la file", "le temps de service",
                "attendre", "la lenteur"],
    "qualite_cuisine": ["la nourriture", "la cuisine", "les plats", "la bouffe", "le goût",
                        "la qualité des plats", "les falafels", "les portions", "la fraîcheur",
                        "les sandwichs", "les frites", "la viande", "les recettes", "le menu"],
    "service_accueil": ["le service", "l'accueil", "le personnel", "les serveurs", "l'équipe",
                        "l'amabilité du staff", "les employés", "la politesse", "le staff",
                        "les vendeurs", "les caissiers"],
    "prix": ["les prix", "le prix", "les tarifs", "le rapport qualité-prix", "l'addition",
             "ce que ça coûte", "la cherté", "le ticket moyen"],
    "hygiene": ["l'hygiène", "la propreté", "les toilettes", "la saleté", "les tables sales",
                "le nettoyage", "les sanitaires"],
    "cadre_ambiance": ["l'ambiance", "le cadre", "le décor", "la salle", "le bruit", "la déco",
                       "les places assises", "le confort", "la musique", "la terrasse"],
    "regularite": ["la régularité", "la constance", "la qualité qui varie",
                   "les différences d'une visite à l'autre", "l'irrégularité",
                   "la qualité pas toujours pareille"],
    "emporter": ["la vente à emporter", "le take away", "les commandes à emporter",
                 "l'emballage", "le comptoir à emporter", "les sacs à emporter"],
}
SYN_THEMES_EN = {
    "attente": ["the waiting time", "the queue", "the wait"],
    "qualite_cuisine": ["the food", "the dishes", "the taste"],
    "service_accueil": ["the staff", "the service"],
    "prix": ["the prices", "value for money"],
    "hygiene": ["cleanliness", "hygiene"],
    "cadre_ambiance": ["the atmosphere", "the ambiance"],
    "regularite": ["consistency"],
    "emporter": ["takeaway", "the packaging"],
}
# Le thème exprimé par une tournure (« on attend trop »), pas seulement par un nom.
PHRASES_THEMES = {
    "attente": ["on attend trop", "c'est trop long", "le service est lent",
                "il faut attendre longtemps", "on fait la queue des heures",
                "c'est long pour être servi", "on est servis vite"],
    "qualite_cuisine": ["c'est bon", "c'est pas bon", "la bouffe est mauvaise",
                        "c'est délicieux", "les plats sont froids", "c'est fade",
                        "les portions sont petites"],
    "service_accueil": ["le staff est sympa", "on est mal accueillis",
                        "les serveurs sont désagréables", "l'équipe est souriante",
                        "le personnel est impoli"],
    "prix": ["c'est trop cher", "on est chers", "c'est hors de prix", "c'est abordable",
             "l'addition pique", "ça coûte trop"],
    "hygiene": ["c'est sale", "c'est propre", "les toilettes sont sales",
                "les tables ne sont pas nettoyées"],
    "cadre_ambiance": ["c'est bruyant", "il n'y a pas de place", "on est serrés",
                       "la salle est agréable", "il fait trop chaud dedans"],
    "regularite": ["c'est pas toujours pareil", "la qualité varie",
                   "ça change d'une fois à l'autre", "c'était mieux avant"],
    "emporter": ["les sacs se déchirent", "les commandes à emporter sont mal emballées",
                 "le take away est lent", "les plats à emporter arrivent froids"],
}
CLIENTS = ["les clients", "les gens", "mes clients", "la clientèle", "les consommateurs",
           "les visiteurs", "nos clients", "les touristes"]
AVIS = ["avis", "commentaires", "retours", "critiques", "notes", "reviews", "évaluations"]
PRECEDENTE = ["la semaine dernière", "la semaine d'avant", "la semaine précédente",
              "il y a une semaine", "sur la semaine passée", "la semaine passée", "lundi dernier"]
COURANTE = ["cette semaine", "sur la semaine", "en ce moment", "ces derniers jours",
            "ces 7 derniers jours", "", "", ""]
POL = {"tous": ["", "clients", "récents", "de la semaine"],
       "negatif": ["négatifs", "négatif", "mauvais", "critiques", "pas contents", "à 1 étoile"],
       "positif": ["positifs", "positif", "bons", "élogieux", "à 5 étoiles", "sympas"]}
POL_EN = {"tous": "some", "negatif": "negative", "positif": "positive"}

G = {
    "resume": [
        "Résume ma semaine", "Fais-moi un résumé {p}", "Comment s'est passée la semaine ?",
        "Bilan {p} ?", "Donne-moi le bilan {p}", "Qu'est-ce que je dois retenir {p} ?",
        "Alors, c'était comment {p} ?", "Fais le point {p}", "Synthèse {p} stp",
        "Raconte-moi la semaine en quelques lignes", "En bref, ça donne quoi {p} ?",
        "Tu peux me faire un récap {p} ?", "Quoi de neuf dans les {av} {p} ?",
        "Vue d'ensemble {p}", "Comment vont mes {av} {p} ?", "Résumé des {av} {p}",
        "Qu'ont dit {cl} {p}, en gros ?", "La semaine en résumé", "Topo de la semaine ?",
        "Résumé", "Récap", "Bilan", "Je veux un résumé de mes {av}",
        "Que s'est-il passé côté {av} {p} ?", "État des lieux {p}",
        "Comment ça s'est passé avec {cl} {p} ?", "Ça s'est bien passé {p} ?",
        "Un point rapide sur mes {av} ?", "Quelles sont les grandes lignes {p} ?",
        "Donne-moi une vue globale de mes {av}", "Résume-moi ce que disent {cl}",
        "Ma semaine en trois phrases", "Overview de la semaine ?",
        "Give me a summary of the week", "How did the week go?", "Weekly recap please",
    ],
    "probleme": [
        "Quel est mon problème n°1 {p} ?", "Qu'est-ce qui ne va pas {p} ?",
        "De quoi se plaignent {cl} {p} ?", "Pourquoi {cl} sont mécontents {p} ?",
        "Quels sont les points négatifs {p} ?", "Qu'est-ce qui coince {p} ?",
        "C'est quoi la plus grosse critique {p} ?", "Les principales plaintes {p} ?",
        "Où est-ce que je perds des clients ?", "Qu'est-ce qui énerve {cl} {p} ?",
        "Sur quoi je dois faire attention en priorité ?", "Quel est le point faible {p} ?",
        "Pourquoi j'ai des mauvais {av} {p} ?", "Quels reproches on me fait {p} ?",
        "Qu'est-ce que {cl} n'aiment pas ?", "Le problème principal {p} ?",
        "Quel est le sujet qui fâche {p} ?", "Qu'est-ce qui fait baisser ma note ?",
        "Les {av} négatifs parlent de quoi ?", "Mon point noir {p} ?",
        "Qu'est-ce qui revient le plus dans les critiques ?", "Problèmes {p} ?",
        "Ce qui déplaît le plus {p} ?", "Il y a un souci {p} ?",
        "Qu'est-ce qui déçoit {cl} {p} ?", "Les plaintes les plus fréquentes ?",
        "Pourquoi {cl} râlent {p} ?", "La critique numéro un ?",
        "Quel aspect est le plus critiqué {p} ?", "Où est-ce que ça pêche ?",
        "Qu'est-ce qui pose problème dans les {av} ?", "Qu'est-ce qui cloche {p} ?",
        "What is my main problem this week?", "What are customers complaining about?",
        "Biggest complaint?",
    ],
    "points_forts": [
        "Qu'est-ce qui plaît à {cl} {p} ?", "Quels sont mes points forts {p} ?",
        "De quoi {cl} sont contents {p} ?", "Qu'est-ce qui marche bien {p} ?",
        "Sur quoi on me félicite {p} ?", "Les points positifs {p} ?",
        "Qu'est-ce que {cl} adorent ?", "Ce qu'on fait de mieux selon les {av} ?",
        "Pourquoi {cl} reviennent ?", "Quels compliments {p} ?",
        "Qu'est-ce qui fait plaisir à {cl} {p} ?", "Mes forces d'après les {av} ?",
        "Ce que {cl} apprécient le plus ?", "Qu'est-ce qui est apprécié {p} ?",
        "Les {av} positifs parlent de quoi ?", "Mon point fort numéro un ?",
        "Qu'est-ce qu'on fait bien ?", "Qu'est-ce qui rend {cl} heureux ?",
        "De quoi on peut être fiers {p} ?", "Les éloges {p} ?", "Points forts ?",
        "Ce qui fonctionne {p} ?", "Qu'est-ce que {cl} recommandent chez nous ?",
        "Pour quoi {cl} nous mettent 5 étoiles ?", "Nos réussites {p} ?",
        "Qu'est-ce qui ressort de positif {p} ?", "Ce qu'il faut garder absolument ?",
        "What do customers like?", "What are my strengths this week?",
    ],
    "theme": [
        "Que disent {cl} sur {t} {p} ?", "Et {t} {p}, ça donne quoi ?",
        "Comment est perçu(e) {t} {p} ?", "{cl} parlent de {t} ?",
        "Il y a des remarques sur {t} {p} ?", "Avis sur {t} ?", "{t} c'est comment {p} ?",
        "Est-ce que {t} pose problème {p} ?", "Parle-moi de {t}",
        "Les retours concernant {t} {p} ?", "Qu'en est-il de {t} {p} ?",
        "Combien d'{av} parlent de {t} {p} ?", "{cl} sont satisfaits de {t} ?",
        "On se plaint de {t} {p} ?", "Point sur {t} {p}", "{t} ?", "Et {t} ?",
        "Qu'est-ce que {cl} pensent de {t} ?", "{t}, ça va ou pas ?",
        "Les {av} mentionnent {t} ?", "{t} : positif ou négatif {p} ?",
        "Est-ce que {cl} aiment {t} ?", "Quel retour sur {t} {p} ?",
        "{cl} trouvent quoi de {t} ?", "Niveau {t}, on en est où ?",
        "Il se dit quoi sur {t} ?", "Côté {t}, des critiques ?",
        "{t} est bien noté ?", "Des compliments sur {t} ?", "Comment {cl} jugent {t} ?",
        "Le ressenti sur {t} {p} ?", "Analyse {t} {p}",
        "{cl} trouvent que {tp} ?", "Est-ce que {cl} disent que {tp} ?",
        "{cl} se plaignent que {tp} ?", "On me reproche que {tp} ?",
        "Il paraît que {tp}, c'est vrai ?", "Les {av} disent que {tp} ?",
        "C'est vrai que {tp} ?", "Beaucoup de {av} disent que {tp} ?",
        "What do people say about {t}?", "Any feedback on {t}?",
    ],
    "comparaison": [
        "Compare avec la semaine précédente", "C'est mieux que la semaine dernière ?",
        "Évolution par rapport à la semaine d'avant ?", "Est-ce que ça s'améliore ?",
        "Je progresse ou pas ?", "Ça va mieux ou moins bien qu'avant ?",
        "Quelle tendance par rapport à la semaine passée ?", "On est en hausse ou en baisse ?",
        "Différence avec la semaine dernière ?", "Comment ça évolue ?",
        "Est-ce que la situation se dégrade ?", "Plus ou moins d'{av} positifs qu'avant ?",
        "Ça remonte ?", "On s'améliore ?", "La tendance ?", "Évolution ?",
        "Est-ce que ma note baisse ?", "Par rapport à la semaine dernière, ça donne quoi ?",
        "Comparaison semaine précédente", "Mieux ou pire qu'il y a 7 jours ?",
        "Est-ce que {cl} sont plus contents qu'avant ?", "Les choses vont dans le bon sens ?",
        "Il y a du progrès ?", "C'est en train de chuter ?", "Ça bouge par rapport à avant ?",
        "Est-ce que les {av} s'améliorent d'une semaine à l'autre ?",
        "Compare to last week", "Is it getting better?",
    ],
    "a_verifier": [
        "Quels {av} dois-je vérifier {p} ?", "Sur quels {av} le modèle hésite ?",
        "Il y a des {av} douteux {p} ?", "Les {av} incertains {p} ?",
        "Montre les {av} à vérifier", "Où l'IA n'est pas sûre d'elle ?",
        "Quels {av} relire à la main ?", "Les {av} avec une confiance faible {p} ?",
        "Combien d'{av} à vérifier {p} ?", "Y a-t-il des {av} mal classés ?",
        "Quelles analyses sont fragiles ?", "Où le modèle a pu se tromper ?",
        "Les {av} où tu hésites ?", "Tu as des doutes sur certains {av} ?",
        "Quels {av} je dois contrôler moi-même ?", "Les cas ambigus {p} ?",
        "À vérifier ?", "Les {av} à relire ?", "Lesquels sont incertains ?",
        "Tes erreurs possibles {p} ?", "Qu'est-ce que je dois corriger ?",
        "Les {av} que l'IA n'a pas su classer ?", "Which reviews should I double check?",
    ],
    "actions": [
        "Que dois-je faire {p} ?", "Quelles actions me recommandes-tu ?",
        "Qu'est-ce que je peux améliorer ?", "Des conseils pour la semaine prochaine ?",
        "Comment améliorer {t} ?", "Que faire pour {t} ?", "Quelles priorités pour lundi ?",
        "Par quoi je commence pour améliorer mes {av} ?", "Tes recommandations ?",
        "Comment régler le problème de {t} ?", "Quoi mettre en place en priorité ?",
        "Plan d'action pour la semaine prochaine ?", "Quelle est l'action la plus urgente ?",
        "Comment faire mieux ?", "Que changer en priorité ?", "Des idées d'amélioration ?",
        "Comment je réduis les plaintes sur {t} ?", "Qu'est-ce que tu me conseilles ?",
        "{cl} disent que {tp}, je fais quoi ?", "Que faire si {tp} ?",
        "Actions ?", "Conseils ?", "On fait quoi maintenant ?",
        "Comment rendre {cl} plus contents ?", "Quelles mesures prendre pour {t} ?",
        "Que dire à mon équipe lundi ?", "Comment corriger le tir ?",
        "Quelle décision prendre cette semaine ?", "Comment améliorer ma note ?",
        "What should I do next week?", "How can I improve {t}?",
    ],
    "humeur": [
        "Quelle est l'humeur de {cl} {p} ?", "{cl} sont-ils en colère {p} ?",
        "Quelles émotions dans les {av} {p} ?", "{cl} sont frustrés ?",
        "Il y a de la déception {p} ?", "Comment se sentent {cl} {p} ?",
        "Combien de clients déçus {p} ?", "Le moral de {cl} {p} ?",
        "Ils sont plutôt joyeux ou énervés ?", "Répartition des humeurs {p} ?",
        "{cl} sont heureux ?", "Il y a de la colère dans les {av} ?",
        "Quel est le ressenti émotionnel {p} ?", "Les émotions dominantes ?",
        "{cl} sont satisfaits ou déçus ?", "Humeur {p} ?", "Le climat chez {cl} ?",
        "Combien de clients en colère ?", "Les {av} sont plutôt énervés ou ravis ?",
        "Quelle ambiance dans les {av} {p}, côté émotions ?", "{cl} sont fâchés ?",
        "How do customers feel?", "Are customers angry this week?",
    ],
    "chiffres": [
        "Quelle est ma note moyenne {p} ?", "Combien d'{av} j'ai reçus {p} ?",
        "Quel pourcentage d'{av} positifs {p} ?", "Combien d'{av} négatifs {p} ?",
        "Donne-moi les chiffres {p}", "Mes stats {p} ?", "Le nombre d'{av} {p} ?",
        "La note sur 5 {p} ?", "Quels sont mes indicateurs {p} ?", "Les KPI {p} ?",
        "Combien de clients ont laissé un avis {p} ?", "Taux d'{av} négatifs {p} ?",
        "Ma note ?", "Combien d'étoiles en moyenne {p} ?", "Volume d'{av} {p} ?",
        "Les chiffres clés", "Statistiques {p}", "Note moyenne", "Nombre d'{av}",
        "Quelle part d'{av} négatifs ?", "Pourcentage de satisfaction {p} ?",
        "J'ai eu beaucoup d'{av} {p} ?", "Combien de {av} au total {p} ?",
        "Mes métriques {p} ?", "Les données chiffrées {p} ?",
        "What is my average rating?", "How many reviews did I get?",
    ],
    "exemples": [
        "Montre-moi des {av} {pol} {p}", "Donne des exemples d'{av} {pol}",
        "Cite-moi un avis {pol} {p}", "Je veux lire des {av} {pol}",
        "Affiche les {av} {pol} sur {t}", "Exemples d'{av} sur {t} {p}",
        "Un avis {pol} à me montrer ?", "Lis-moi un avis {pol}",
        "Des citations de clients sur {t} ?", "Fais-moi lire des {av} {pol}",
        "Je peux voir les {av} {pol} {p} ?", "Copie-moi un avis {pol}",
        "Quelques {av} {pol} stp", "Montre ce que {cl} écrivent sur {t}",
        "Les phrases exactes de {cl} sur {t} ?", "Extrait d'un avis {pol}",
        "Affiche-moi un commentaire {pol}", "Donne-moi le texte d'un avis {pol}",
        "Les verbatims {pol} {p} ?", "Un exemple concret ?",
        "Show me {pol_en} reviews",
    ],
    # Politesse : vocabulaire fermé, tiré dans des listes ({salut}, {merci}, {ok}, {bye}).
    # Les gabarits mis de côté pour le test sont des tournures, pas des mots inconnus.
    "salutation": [
        "{salut}", "{salut} Watchy", "{salut} !", "{salut}, ça va ?", "{salut} Watchy, ça va ?",
        "{salut}, comment tu vas ?", "{salut}, tu vas bien ?", "{salut} {salut}",
        "{salut} à toi", "{salut} l'ami", "{merci}", "{merci} !", "{merci} Watchy",
        "{ok}, {merci}", "{ok} !", "{ok}", "{bye}", "{merci}, {bye}", "{ok}, {bye}",
        "{merci} pour ta réponse", "{merci} pour l'info", "{merci} c'est clair",
        "ça va ?", "tu vas bien ?", "comment ça va ?", "how are you?", "{salut}, how are you?",
        "{salut} toi", "{merci}, c'est top", "{ok} {merci}", "{salut}, je suis là",
        "{salut}, me revoilà", "{bye} Watchy", "{merci} et {bye}", "{salut} :)", "{merci} :)",
    ],
    "aide": [
        "Que sais-tu faire ?", "Comment tu marches ?", "Aide", "Tu sers à quoi ?",
        "Quelles questions je peux te poser ?", "Qu'est-ce que tu peux me dire ?",
        "C'est quoi Watchy ?", "Explique-moi comment t'utiliser", "Help",
        "Tu peux faire quoi pour moi ?", "Liste de tes fonctionnalités ?",
        "Comment ça marche ici ?", "Tu es qui ?", "Je peux te demander quoi ?",
        "Des exemples de questions ?", "Mode d'emploi ?", "Comment je m'en sers ?",
        "Qu'est-ce que tu sais sur mes {av} ?", "Tes capacités ?", "Que peux-tu analyser ?",
        "Tu peux m'aider comment ?", "What can you do?", "Qui es-tu ?", "T'es qui toi ?",
        "Présente-toi", "Tu es une IA ?", "Tu es un robot ?", "Comment tu t'appelles ?",
        "{salut}, tu fais quoi ?", "{salut}, que sais-tu faire ?", "{salut}, tu es qui ?",
        "Who are you?", "{salut}, comment ça marche ?", "Par quoi je commence ?",
        "Je ne sais pas quoi te demander", "Tu peux m'expliquer ce que tu fais ?",
        "{salut}, aide-moi", "Tu comprends quoi comme questions ?", "Help me",
    ],
    "autre": [
        "Comment augmenter mon chiffre d'affaires ?", "Écris-moi un post Instagram",
        "Quel temps fera-t-il demain ?", "Donne-moi une recette de houmous",
        "Pourquoi les {av} du week-end sont pires que ceux de la semaine ?",
        "Compare-moi avec mes concurrents du quartier",
        "Est-ce que je devrais ouvrir un deuxième restaurant ?",
        "Rédige une offre d'emploi pour un serveur", "Raconte-moi une blague",
        "Quel est le meilleur moment pour faire une promotion ?",
        "Combien je devrais payer mes employés ?", "Fais un plan marketing sur 3 mois",
        "Pourquoi les touristes notent moins bien que les habitués ?",
        "Quelle est la capitale de l'Australie ?", "Traduis cet avis en espagnol",
        "Est-ce que mes prix sont plus élevés que ceux de la rue d'à côté ?",
        "Comment fidéliser {cl} sur le long terme ?",
        "Quel impact a eu la pluie sur mes {av} ?", "Prévois mes {av} du mois prochain",
        "Explique-moi le RGPD", "Combien de falafels je vends par jour ?",
        "Quels clients sont venus plusieurs fois ?", "Rédige ma newsletter du mois",
        "Est-ce que je dois changer de fournisseur de pain ?",
        "Quelle est la différence entre mes {av} Google et TripAdvisor sur 6 mois ?",
        "Write a marketing email", "What is the weather in Paris?",
        "Should I hire more staff in summer?", "asdkjh qsd", "?", "ok et donc",
        "Comment répondre à un client qui menace de porter plainte ?",
        "Les {av} en anglais sont-ils plus sévères que ceux en français ?",
        "Pourquoi ma note Google baisse depuis 2 ans ?",
        "Quel serait l'effet d'une hausse de prix de 10 % ?",
        "Combien de chiffre d'affaires j'ai fait ce mois-ci ?", "Calcule ma marge",
        "Qui a gagné le match hier ?", "Aide-moi à faire mes impôts",
        "Trouve-moi un plombier", "Quels plats ajouter à la carte pour l'été ?",
        "Est-ce que je dois ouvrir le dimanche ?", "Organise le planning de mon équipe",
        "Quel logiciel de caisse choisir ?", "Comment obtenir une étoile Michelin ?",
        "Quelle est la meilleure heure pour publier sur TikTok ?",
        "Fais une analyse SWOT de mon restaurant",
        "Quels {av} viennent de clients qui sont déjà venus ?",
        "Corrèle les {av} avec la météo", "Quel est l'âge moyen de {cl} ?",
        "Combien de clients je perds par mois à cause de l'attente ?",
        "Envoie un mail à mon associé", "Programme une réunion lundi",
        "Ecris un poème sur les falafels", "Tu peux coder un site web ?",
        "Est-ce que l'inflation joue sur mes {av} ?", "Comment négocier mon bail ?",
        "Quelle note aurai-je dans un an ?", "Quels mots reviennent le plus depuis 2020 ?",
        "Que pense Gemini de mon resto ?", "Résume-moi l'actualité",
        "Combien coûte une pub Google ?", "Comment devenir franchisé ?",
        "bla bla", "...", "test", "a", "1234",
        "Quelle heure est-il ?", "Tu aimes les falafels ?", "Raconte-moi ta journée",
        "Je m'ennuie", "Tu es de quelle équipe de foot ?", "Chante-moi une chanson",
        "{salut}, quel temps fait-il ?", "{salut}, tu connais un bon resto ?",
        "{salut}, écris-moi un tweet", "Combien font 12 fois 8 ?", "Tu préfères Paris ou Lyon ?",
        "Donne-moi un conseil de vie", "Quelle est la date d'aujourd'hui ?",
        # Longue période ({lp}) : au-delà des deux semaines que notre modèle sait traiter,
        # la question part chez Gemini, qui reçoit l'historique de toutes les semaines.
        "Est-ce que ça s'améliore {lp} ?", "Mes {av} sont meilleurs {lp} ?",
        "Quel est le problème principal {lp} ?", "Résumé {lp}", "Bilan {lp}",
        "Comment a évolué ma note {lp} ?", "Quelle a été ma pire semaine {lp} ?",
        "Quelle a été ma meilleure semaine ?", "Quelle semaine a eu le plus d'{av} ?",
        "Est-ce que {t} s'est amélioré {lp} ?", "Tendance de mes {av} {lp} ?",
        "Comment ont évolué {cl} {lp} ?", "Combien d'{av} {lp} ?", "Note moyenne {lp} ?",
        "Ça monte ou ça descend {lp} ?", "Est-ce que {tp} {lp} ?", "Historique de mes {av}",
        "Courbe de satisfaction {lp}", "{cl} se plaignent moins de {t} {lp} ?",
        "Quelle semaine était la plus négative ?", "On progresse {lp} ?",
        "Évolution du pourcentage d'{av} positifs {lp}", "{salut}, ça a changé {lp} ?",
        "Quels thèmes reviennent le plus {lp} ?", "Ma note a baissé {lp} ?",
    ],
}

SALUTS = ["bonjour", "salut", "coucou", "hello", "bonsoir", "hey", "hi", "yo", "re", "slt",
          "bjr", "cc", "wesh", "salam", "hola", "good morning", "good evening", "hey there",
          "rebonjour", "bonjour bonjour", "hello hello", "kikou", "allo", "bonjour à vous"]
MERCIS = ["merci", "merci beaucoup", "merci bien", "super merci", "top merci", "thanks",
          "thank you", "thx", "merci mille fois", "un grand merci", "parfait merci",
          "nickel merci", "génial merci", "mci", "merci infiniment", "cool merci"]
OKS = ["ok", "d'accord", "parfait", "super", "génial", "top", "nickel", "cool", "ça marche",
       "bien reçu", "compris", "entendu", "great", "perfect", "très bien", "okay", "ok ok",
       "excellent", "impec", "noté"]
BYES = ["bonne journée", "bonne soirée", "à plus", "à demain", "bye", "au revoir", "à bientôt",
        "ciao", "see you", "bonne nuit", "a+", "à la prochaine", "bon service"]
POLITESSE = {"{salut}": SALUTS, "{merci}": MERCIS, "{ok}": OKS, "{bye}": BYES}
LONGUES = ["depuis l'été", "depuis 3 mois", "ces derniers mois", "depuis le début de l'année",
           "cette année", "sur les 6 derniers mois", "depuis septembre", "depuis la rentrée",
           "depuis le printemps", "sur le trimestre", "ce mois-ci", "le mois dernier",
           "depuis le début", "sur toute la période", "ces 10 dernières semaines",
           "depuis juin", "sur l'année", "depuis qu'on suit les avis", "en 2026",
           "sur les deux derniers mois", "depuis cet été", "sur plusieurs mois",
           "these last months", "since summer"]
EMPLACEMENTS = {**POLITESSE, "{lp}": LONGUES}

TEST_FRACTION = 5  # 1 gabarit sur 5 réservé au test

ANGLAIS = ("What", "How", "Is ", "Give", "Any", "Show", "Which", "Compare", "Are ", "Weekly",
           "Thanks", "Help", "Hello", "Write", "Should", "Biggest", "Good morning", "Bye")


def _sans_accents(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn")


def _faute(rng: random.Random, s: str) -> str:
    """Une faute de frappe : lettre doublée, oubliée ou inversée."""
    if len(s) < 6:
        return s
    i = rng.randrange(1, len(s) - 2)
    if not s[i].isalpha():
        return s
    choix = rng.random()
    if choix < 0.33:
        return s[:i] + s[i] + s[i:]
    if choix < 0.66:
        return s[:i] + s[i + 1:]
    return s[:i] + s[i + 1] + s[i] + s[i + 2:]


def _varier(rng: random.Random, q: str, intention: str = "") -> str:
    q = " ".join(q.split()).replace(" ,", ",")
    q = q[0].upper() + q[1:] if q else q
    if intention not in ("salutation", "autre", "") and rng.random() < 0.15:
        # « Bonjour, quel est mon problème n°1 ? » reste une question sur le problème
        sal = rng.choice(SALUTS)
        debut = rng.choice([f"{sal}, ", f"{sal} Watchy, ", f"{sal} ! ", f"{sal} "])
        q = debut + q[0].lower() + q[1:]
        q = q[0].upper() + q[1:]
    elif intention not in ("salutation", "") and rng.random() < 0.05:
        q = q.rstrip(" ?!.") + rng.choice([", merci", " merci", ", thanks", " stp merci"])
    if rng.random() < 0.15:
        q = rng.choice(["Watchy, ", "Dis-moi, ", "Stp ", "Hey Watchy ", "Alors ", "Dis ",
                        "Question : ", "Euh ", "Au fait, "]) + q[0].lower() + q[1:]
    if rng.random() < 0.10:
        q = q.rstrip(" ?") + rng.choice([" stp", " svp", " s'il te plaît", " vite fait", " ?"])
    if rng.random() < 0.30:
        q = q.lower()
    if rng.random() < 0.25:
        q = _sans_accents(q)
    if rng.random() < 0.20:
        q = q.rstrip(" ?!.")
    for _ in range(2):
        if rng.random() < 0.15:
            q = _faute(rng, q)
    return q


def _instancier(rng: random.Random, intention: str, gabarit: str) -> dict:
    anglais = gabarit.startswith(ANGLAIS)
    theme, periode, polarite = "aucun", "courante", "tous"
    q = gabarit
    if "{t}" in q:
        if intention in ("theme", "actions") or rng.random() < 0.7:
            theme = rng.choice(THEMES[1:])
            q = q.replace("{t}", rng.choice((SYN_THEMES_EN if anglais else SYN_THEMES)[theme]))
        else:  # exemples sans thème : on retire « sur {t} »
            for coupe in (" sur {t}", " de {t}"):
                q = q.replace(coupe, "")
            q = q.replace("{t}", "")
    if "{tp}" in q:
        theme = rng.choice(THEMES[1:])
        q = q.replace("{tp}", rng.choice(PHRASES_THEMES[theme]))
        for a, b in (("que on ", "qu'on "), ("que il ", "qu'il "), ("que les", "que les"),
                     ("que ça", "que ça"), ("si il", "s'il")):
            q = q.replace(a, b)
    if "{pol}" in q or "{pol_en}" in q:
        polarite = rng.choice(POLARITES)
        q = q.replace("{pol}", rng.choice(POL[polarite])).replace("{pol_en}", POL_EN[polarite])
    if "{p}" in q:
        if rng.random() < 0.3:
            periode = "precedente"
            q = q.replace("{p}", rng.choice(PRECEDENTE))
        else:
            q = q.replace("{p}", rng.choice(COURANTE))
    for cle, mots in EMPLACEMENTS.items():
        while cle in q:
            q = q.replace(cle, rng.choice(mots), 1)
    while "{cl}" in q:
        q = q.replace("{cl}", rng.choice(CLIENTS), 1)
    while "{av}" in q:
        q = q.replace("{av}", rng.choice(AVIS), 1)
    q = q.replace("d'commentaires", "de commentaires").replace("d'retours", "de retours") \
         .replace("d'critiques", "de critiques").replace("d'notes", "de notes") \
         .replace("d'reviews", "de reviews").replace("à les", "aux").replace("de les", "des") \
         .replace("de le ", "du ").replace("à le ", "au ")
    return {"question": _varier(rng, q, intention), "intention": intention, "theme": theme,
            "polarite": polarite, "periode": periode}


def generer(n_par_gabarit: int = 30, graine: int = 0) -> dict[str, list[dict]]:
    """{"train": [...], "test": [...]} ; les gabarits du test ne sont jamais vus."""
    rng = random.Random(graine)
    jeux: dict[str, list[dict]] = {"train": [], "test": []}
    for intention in INTENTIONS:
        for k, gabarit in enumerate(G[intention]):
            part = "test" if k % TEST_FRACTION == TEST_FRACTION - 1 else "train"
            # un gabarit à variables donne beaucoup de variantes ; un gabarit fixe, peu
            variables = any(v in gabarit for v in ("{t}", "{p}", "{cl}", "{av}", "{pol}",
                                                   "{tp}", *EMPLACEMENTS))
            n = n_par_gabarit if variables else max(6, n_par_gabarit // 4)
            vus = set()
            for _ in range(n):
                ex = _instancier(rng, intention, gabarit)
                if ex["question"] not in vus:
                    vus.add(ex["question"])
                    jeux[part].append(ex)
    for v in jeux.values():
        rng.shuffle(v)
    return jeux


def _q(question, intention, theme="aucun", polarite="tous", periode="courante") -> dict:
    return {"question": question, "intention": intention, "theme": theme, "polarite": polarite,
            "periode": periode}


# Second test, écrit à la main sans gabarit : formulations naturelles de gérant.
QUESTIONS_REELLES = [
    _q("c'était comment cette semaine niveau avis ?", "resume"),
    _q("j'ai pas eu le temps de lire mes avis, tu me fais un topo ?", "resume"),
    _q("bilan rapide de la semaine dernière", "resume", periode="precedente"),
    _q("en deux mots, la semaine ?", "resume"),
    _q("raconte moi ce qui s'est dit sur nous", "resume"),
    _q("j'ai raté quoi dans les commentaires ?", "resume"),
    _q("qu'est ce qui a fait râler les clients ?", "probleme"),
    _q("c'est quoi le souci principal en ce moment", "probleme"),
    _q("y a un truc qui revient dans les critiques ?", "probleme"),
    _q("pourquoi autant de mauvaises notes la semaine passée ?", "probleme",
       periode="precedente"),
    _q("ce qui fâche le plus nos clients ?", "probleme"),
    _q("dis moi ce qui va pas", "probleme"),
    _q("qu'est-ce que les gens aiment chez nous ?", "points_forts"),
    _q("nos atouts selon les clients", "points_forts"),
    _q("de quoi je peux me vanter ?", "points_forts"),
    _q("les clients trouvent qu'on attend trop ?", "theme", "attente"),
    _q("ça se passe comment niveau queue ?", "theme", "attente"),
    _q("les gens trouvent ça cher ?", "theme", "prix"),
    _q("des retours sur la propreté des toilettes ?", "theme", "hygiene"),
    _q("le staff est sympa d'après les avis ?", "theme", "service_accueil"),
    _q("les falafels sont bons selon les clients ?", "theme", "qualite_cuisine"),
    _q("et la musique, le bruit dans la salle ?", "theme", "cadre_ambiance"),
    _q("les emballages à emporter tiennent le coup ?", "theme", "emporter"),
    _q("est-ce que la qualité est la même à chaque fois ?", "theme", "regularite"),
    _q("on parle de l'accueil dans les avis ?", "theme", "service_accueil"),
    _q("les portions sont jugées comment ?", "theme", "qualite_cuisine"),
    _q("on fait mieux que la semaine d'avant ?", "comparaison"),
    _q("ça monte ou ça descend ?", "comparaison"),
    _q("tendance par rapport à lundi dernier", "comparaison"),
    _q("on est meilleurs qu'il y a une semaine ?", "comparaison"),
    _q("lesquels je dois relire moi-même ?", "a_verifier"),
    _q("t'es pas sûr de quels avis ?", "a_verifier"),
    _q("y a des avis que t'as peut-être mal compris ?", "a_verifier"),
    _q("je fais quoi lundi pour m'améliorer ?", "actions"),
    _q("une idée pour réduire l'attente ?", "actions", "attente"),
    _q("comment rendre l'équipe plus accueillante ?", "actions", "service_accueil"),
    _q("t'aurais un conseil pour la propreté ?", "actions", "hygiene"),
    _q("les clients sont énervés ?", "humeur"),
    _q("ils sont contents ou déçus en général ?", "humeur"),
    _q("il y a beaucoup de gens frustrés ?", "humeur"),
    _q("j'ai combien d'avis la semaine dernière ?", "chiffres", periode="precedente"),
    _q("ma note moyenne ?", "chiffres"),
    _q("quel % de négatifs ?", "chiffres"),
    _q("combien de commentaires cette semaine ?", "chiffres"),
    _q("montre un mauvais avis", "exemples", polarite="negatif"),
    _q("fais-moi lire un bon commentaire", "exemples", polarite="positif"),
    _q("des avis qui parlent du prix ?", "exemples", "prix"),
    _q("affiche moi les commentaires négatifs", "exemples", polarite="negatif"),
    _q("merci c'est top", "salutation"),
    _q("yo", "salutation"),
    _q("bonjour !", "salutation"),
    _q("tu peux m'aider à quoi exactement ?", "aide"),
    _q("comment je te pose une question ?", "aide"),
    _q("fais-moi un flyer pour la fête des pères", "autre"),
    _q("quel salaire pour un cuisinier à Paris ?", "autre"),
    _q("est-ce que les avis du dimanche sont différents de ceux du mardi ?", "autre"),
    _q("compare mes avis avec ceux de Chez Hanna", "autre"),
    _q("tu connais un bon comptable ?", "autre"),
    _q("pourquoi les clients japonais mettent moins d'étoiles ?", "autre"),
    _q("combien je gagne par client ?", "autre"),
    _q("aide moi à recruter un cuisinier", "autre"),
    _q("what's the main complaint?", "probleme"),
    _q("how many reviews last week?", "chiffres", periode="precedente"),
]

# Troisième test, écrit à la main avant le réentraînement de décembre : politesse,
# présentation, et salutation suivie d'une vraie question (c'est la question qui compte).
QUESTIONS_POLITESSE = [
    _q("hello", "salutation"),
    _q("coucou", "salutation"),
    _q("Bonjour Watchy !", "salutation"),
    _q("slt", "salutation"),
    _q("hey ça va ?", "salutation"),
    _q("re", "salutation"),
    _q("bonsoir watchy", "salutation"),
    _q("merci beaucoup !", "salutation"),
    _q("ok super", "salutation"),
    _q("bonne soirée", "salutation"),
    _q("cool, merci watchy", "salutation"),
    _q("hi there", "salutation"),
    _q("qui es-tu ?", "aide"),
    _q("tu es une IA ?", "aide"),
    _q("hi, what can you do?", "aide"),
    _q("salut, tu sers à quoi ?", "aide"),
    _q("quelle heure est-il ?", "autre"),
    _q("salut, tu me fais une blague ?", "autre"),
    _q("salut, quel est mon problème principal cette semaine ?", "probleme"),
    _q("hello, résume-moi la semaine", "resume"),
    _q("bonjour, que disent les clients du prix ?", "theme", theme="prix"),
    _q("coucou, combien d'avis cette semaine ?", "chiffres"),
    _q("hey, on fait mieux que la semaine dernière ?", "comparaison"),
    _q("bonjour, des avis à vérifier ?", "a_verifier"),
]


# Quatrième test, écrit à la main en décembre avant l'ajout de l'historique : les questions
# sur une longue période partent chez Gemini (« autre ») ; celles sur la semaine restent à nous.
QUESTIONS_PERIODE = [
    _q("est-ce que ça s'améliore depuis l'été ?", "autre"),
    _q("c'était quoi ma pire semaine ?", "autre"),
    _q("comment a évolué ma note depuis septembre", "autre"),
    _q("les clients se plaignent moins de l'attente qu'il y a 3 mois ?", "autre",
       theme="attente"),
    _q("bilan du trimestre", "autre"),
    _q("résumé de l'année", "autre"),
    _q("on va mieux qu'au printemps ?", "autre"),
    _q("quels sont les problèmes qui reviennent depuis des mois ?", "autre"),
    _q("et par rapport à la semaine dernière ?", "comparaison"),
    _q("ça va mieux que la semaine passée ?", "comparaison"),
    _q("résume ma semaine", "resume"),
    _q("quel est mon problème n°1 ?", "probleme"),
]
