#!/usr/bin/env bash
# Contrôle d'une version du site avant de lui donner du trafic. N'écrit rien, ne coûte rien.
#   bash outils/verifier_site.sh https://…run.app
set -euo pipefail
url="${1:?adresse du site attendue}"
url="${url%/}"
echecs=0

# attendre <libellé> <code HTTP> <texte attendu dans la réponse> <options curl…>
attendre() {
  local libelle="$1" code="$2" texte="$3" reponse obtenu
  shift 3
  reponse=$(curl -sS --max-time 60 --retry 3 --retry-connrefused -w '\n%{http_code}' "$@") || true
  obtenu="${reponse##*$'\n'}"
  if [[ "$obtenu" == "$code" && "$reponse" == *"$texte"* ]]; then
    echo "ok     $libelle"
  else
    echo "ÉCHEC  $libelle : HTTP $obtenu (attendu : $code, avec « $texte »)"
    echecs=$((echecs + 1))
  fi
}

attendre "page d'accueil" 200 "WatchMyBusiness" "$url/"
attendre "lecture de BigQuery" 200 "as-du-fallafel" "$url/api/etablissements"
attendre "rapports de notre modèle" 200 "semaine_id" \
  "$url/api/rapports?etablissement=as-du-fallafel&limite=1"
# Le site est public : une création acceptée sans code dépenserait des crédits Apify.
# url_maps vide : même si la protection sautait, rien ne serait créé.
attendre "création refusée sans code" 401 "code d" -X POST "$url/api/etablissements" \
  -H "Content-Type: application/json" -d '{"nom": "Controle automatique", "url_maps": ""}'

exit "$((echecs > 0))"
