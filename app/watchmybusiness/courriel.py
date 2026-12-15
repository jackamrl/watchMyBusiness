"""Envoi du rapport par SMTP (facultatif : sans configuration, on s'abstient)."""

from __future__ import annotations

import html
import json
import logging
import os
import re
import smtplib
from datetime import date
from email.message import EmailMessage

from . import secrets, taxonomie
from .config import Config

journal = logging.getLogger(__name__)


# Les messageries ignorent les feuilles de style et flexbox : tableaux et styles en ligne.
URL_TABLEAU = os.environ.get(
    "URL_TABLEAU", "https://wmb-web-dvkcxrfe6q-ew.a.run.app/watchy/")
VERT, ROUGE, AMBRE, GRIS = "#059669", "#e11d48", "#d97706", "#64748b"
ENCRE, DOUX, TRAIT = "#0f172a", "#64748b", "#e2e8f0"
TENDANCES = {
    "positive": ("Tendance positive", VERT, "#ecfdf5"),
    "negative": ("Tendance négative", ROUGE, "#fff1f2"),
    "mitigee": ("Tendance mitigée", AMBRE, "#fffbeb"),
}
MOIS = ("janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août",
        "septembre", "octobre", "novembre", "décembre")


def _fr(nombre) -> str:
    return "—" if nombre is None else f"{float(nombre):g}".replace(".", ",")


def _jour(valeur) -> str:
    d = valeur if isinstance(valeur, date) else date.fromisoformat(str(valeur)[:10])
    return f"{'1er' if d.day == 1 else d.day} {MOIS[d.month - 1]}"


def _markdown_vers_html(texte: str) -> str:
    lignes = []
    for ligne in html.escape(texte).splitlines():
        ligne = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", ligne)
        if ligne.startswith("## "):
            lignes.append(f"<h3 style='margin:18px 0 6px;font-size:15px;color:{ENCRE}'>"
                          f"{ligne[3:]}</h3>")
        elif re.match(r"^\s*([-*]|\d+\.)\s", ligne):
            puce = re.sub(r"^\s*([-*]|\d+\.)\s", "", ligne)
            lignes.append(f"<p style='margin:4px 0 4px 12px'>• {puce}</p>")
        elif ligne.strip():
            lignes.append(f"<p style='margin:4px 0'>{ligne}</p>")
    return "\n".join(lignes)


def _carte(valeur: str, libelle: str, couleur: str) -> str:
    return (f'<td width="25%" align="center" style="padding:14px 4px;border:1px solid {TRAIT};'
            f'border-radius:12px"><div style="font-size:22px;font-weight:bold;color:{couleur}">'
            f'{valeur}</div><div style="font-size:12px;color:{DOUX};padding-top:2px">'
            f"{libelle}</div></td>")


def _repartition(rapport: dict) -> str:
    categories = (("positif", VERT, "positifs"), ("mixte", AMBRE, "mitigés"),
                  ("neutre", "#94a3b8", "neutres"), ("negatif", ROUGE, "négatifs"))
    parts = [(float(rapport.get(f"pct_{cle}") or 0), c, nom) for cle, c, nom in categories]
    parts = [p for p in parts if p[0] > 0]
    if not parts:
        return ""
    barre = "".join(f'<td width="{pct:g}%" height="12" bgcolor="{c}" '
                    f'style="font-size:0;line-height:12px">&nbsp;</td>' for pct, c, _ in parts)
    legende = " &nbsp; ".join(f'<span style="color:{c}">●</span> {_fr(pct)}&nbsp;% {nom}'
                              for pct, c, nom in parts)
    return (f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" '
            f'style="margin-top:18px"><tr>{barre}</tr></table>'
            f'<div style="font-size:12px;color:{DOUX};padding-top:8px">{legende}</div>')


def _themes(titre: str, themes: list[dict], maximum: int, couleur: str, vide: str) -> str:
    lignes = ""
    for t in themes:
        nom = html.escape(t.get("libelle") or taxonomie.libelle(t["theme"]))
        largeur = max(4, round(100 * t["occurrences"] / maximum))
        lignes += (
            f'<tr><td style="padding:7px 0 3px;font-size:14px">{nom}</td>'
            f'<td align="right" style="font-size:13px;color:{DOUX}">{t["occurrences"]} avis</td>'
            f'</tr><tr><td colspan="2"><table role="presentation" width="{largeur}%" '
            f'cellpadding="0" cellspacing="0"><tr><td height="6" bgcolor="{couleur}" '
            'style="font-size:0;line-height:6px;border-radius:3px">&nbsp;</td></tr></table>'
            "</td></tr>")
    lignes = lignes or f'<tr><td style="color:{DOUX};padding-top:6px">{vide}</td></tr>'
    return (f'<h3 style="margin:26px 0 4px;font-size:16px;color:{couleur}">{titre}</h3>'
            f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0">{lignes}'
            "</table>")


def _analyse(rapport: dict) -> str:
    """Texte du rapport. Celui de notre modèle répète les chiffres et les thèmes déjà
    mis en forme : on n'en garde que les avis à vérifier."""
    synthese = rapport["synthese"] or ""
    if not str(rapport.get("modele") or "").startswith("maison"):
        return _markdown_vers_html(synthese)
    for section in synthese.split("## ")[1:]:
        if section.startswith("À vérifier"):
            return ('<div style="margin-top:24px;padding:2px 16px 12px;background:#f5f3ff;'
                    'border-radius:12px;color:#4c1d95">'
                    f'{_markdown_vers_html("## " + section)}</div>')
    return ""


def construire(etab: dict, rapport: dict) -> EmailMessage:
    message = EmailMessage()
    libelle, couleur, fond = TENDANCES.get(rapport["tendance"], ("Peu d'avis", GRIS, "#f8fafc"))
    # Un retour à la ligne dans le nom serait refusé dans un en-tête.
    nom_brut = " ".join(str(etab["nom"]).split())
    message["Subject"] = (f"{nom_brut} : votre satisfaction client, semaine du "
                          f"{_jour(rapport['periode_debut'])}")
    entete = (
        f"{rapport['nb_avis']} avis · note moyenne {_fr(rapport['note_moyenne'])} / 5 · "
        f"{_fr(rapport['pct_positif'])} % positifs · {_fr(rapport['pct_negatif'])} % négatifs"
    )
    message.set_content(
        f"{entete}\n\n{rapport['synthese']}\n\nTableau de bord : {URL_TABLEAU}")
    nom = html.escape(nom_brut)
    forts, faibles = (json.loads(rapport.get(c) or "[]")[:4]
                      for c in ("top_positifs", "top_negatifs"))
    # Même échelle pour les deux listes : 2 avis ne doivent pas paraître autant que 10.
    maximum = max((t["occurrences"] for t in forts + faibles), default=1)
    cartes = (_carte(str(rapport["nb_avis"]), "avis", ENCRE)
              + _carte(f"{_fr(rapport['note_moyenne'])}&nbsp;/&nbsp;5", "note moyenne", AMBRE)
              + _carte(f"{_fr(rapport['pct_positif'])}&nbsp;%", "positifs", VERT)
              + _carte(f"{_fr(rapport['pct_negatif'])}&nbsp;%", "négatifs", ROUGE))
    message.add_alternative(
        f"""<!DOCTYPE html>
<html lang="fr"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"></head>
<body style="margin:0;background:#f1f5f9">
<div style="display:none;max-height:0;overflow:hidden">{html.escape(entete)}</div>
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" bgcolor="#f1f5f9">
<tr><td align="center" style="padding:24px 10px">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" bgcolor="#ffffff"
 style="max-width:600px;border-radius:16px;font-family:Arial,Helvetica,sans-serif;
 font-size:14px;line-height:1.5;color:{ENCRE}">
<tr><td bgcolor="{ENCRE}" style="padding:20px 28px;border-radius:16px 16px 0 0;color:#ffffff">
<div style="font-size:19px;font-weight:bold">
Watch<span style="color:#34d399">My</span>Business</div>
<div style="font-size:12px;color:#cbd5e1">Satisfaction client, semaine après semaine</div></td></tr>
<tr><td style="padding:26px 28px 30px">
<h2 style="margin:0;font-size:24px;line-height:1.25">{nom}</h2>
<div style="color:{DOUX};padding:4px 0 12px">Semaine du {_jour(rapport['periode_debut'])}
 au {_jour(rapport['periode_fin'])}</div>
<span style="display:inline-block;padding:5px 12px;border-radius:20px;background:{fond};
 color:{couleur};font-size:13px;font-weight:bold">{libelle}</span>
<table role="presentation" width="100%" cellpadding="0" cellspacing="6"
 style="margin-top:16px"><tr>{cartes}</tr></table>
{_repartition(rapport)}
{_themes("Ce qui a bien fonctionné", forts, maximum, VERT,
         "Aucun point fort récurrent cette semaine.")}
{_themes("Ce qui a posé problème", faibles, maximum, ROUGE,
         "Aucun problème récurrent cette semaine.")}
{_analyse(rapport)}
<table role="presentation" cellpadding="0" cellspacing="0" align="center" style="margin-top:30px">
<tr><td bgcolor="{VERT}" style="border-radius:10px"><a href="{html.escape(URL_TABLEAU)}"
 style="display:inline-block;padding:13px 26px;color:#ffffff;font-weight:bold;
 text-decoration:none">Ouvrir le tableau de bord</a></td></tr></table>
</td></tr>
<tr><td align="center" style="padding:16px 28px;border-top:1px solid {TRAIT};font-size:12px;
 color:{DOUX}">Avis Google Maps analysés automatiquement. Le modèle peut se tromper :
 relisez les avis avant d'agir.</td></tr>
</table></td></tr></table></body></html>""",
        subtype="html",
    )
    return message


def envoyer_rapport(config: Config, etab: dict, rapport: dict) -> str:
    if not (config.smtp_hote and config.smtp_utilisateur):
        return "non_configure"
    mot_de_passe = secrets.lire(config, config.secret_smtp, obligatoire=False)
    if not mot_de_passe:
        return "non_configure"

    message = construire(etab, rapport)
    message["From"] = config.email_expediteur or config.smtp_utilisateur
    message["To"] = etab["email_manager"]
    try:
        with smtplib.SMTP(config.smtp_hote, config.smtp_port, timeout=30) as smtp:
            smtp.starttls()
            smtp.login(config.smtp_utilisateur, mot_de_passe)
            smtp.send_message(message)
    except (smtplib.SMTPException, OSError) as erreur:
        journal.error("Envoi e-mail à %s impossible : %s", etab["email_manager"], erreur)
        return "echec"
    return "envoye"
