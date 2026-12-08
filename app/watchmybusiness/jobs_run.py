"""Lancement de Cloud Run Jobs depuis l'API web (corrections, nouvel établissement)."""

from __future__ import annotations

import json
import logging
import urllib.error
import urllib.request

from .config import Config

journal = logging.getLogger(__name__)


def lancer(config: Config, nom_job: str, env: dict[str, str] | None = None) -> None:
    """POST …/jobs/{nom}:run avec overrides d'environnement optionnels."""
    import google.auth
    import google.auth.transport.requests

    creds, _ = google.auth.default(scopes=["https://www.googleapis.com/auth/cloud-platform"])
    creds.refresh(google.auth.transport.requests.Request())
    url = (f"https://run.googleapis.com/v2/projects/{config.projet}/locations/"
           f"{config.region}/jobs/{nom_job}:run")
    corps: dict = {}
    if env:
        corps = {
            "overrides": {
                "containerOverrides": [{
                    "env": [{"name": k, "value": v} for k, v in env.items()],
                }],
            },
        }
    req = urllib.request.Request(
        url,
        data=json.dumps(corps).encode("utf-8"),
        method="POST",
        headers={"Authorization": f"Bearer {creds.token}", "Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            resp.read()
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"lancement job {nom_job} : HTTP {e.code} {detail}") from e
    journal.info("job %s lancé%s", nom_job, f" ({env})" if env else "")
