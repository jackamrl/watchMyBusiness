"""Accès gérant : un code partagé protège tout ce qui écrit ou coûte de l'argent.

Le code est dans Secret Manager (`code-gerant`). Une fois saisi, le navigateur reçoit un
cookie signé, illisible par le JavaScript, valable 12 h. Changer le code invalide toutes
les sessions. Sans code configuré, les écritures sont refusées.
"""

from __future__ import annotations

import hashlib
import hmac
import os
import threading
import time

from . import secrets
from .config import Config

COOKIE = "wmb_session"
DUREE_S = 12 * 3600
_RELECTURE_S = 60
_verrou = threading.Lock()
_memoire: dict[str, tuple[float, str | None]] = {}


def code(config: Config) -> str | None:
    """Code en vigueur, relu au plus une fois par minute."""
    with _verrou:
        lu = _memoire.get("code")
        if lu and time.monotonic() - lu[0] < _RELECTURE_S:
            return lu[1]
    valeur = secrets.lire(
        config, os.environ.get("SECRET_CODE_GERANT", "code-gerant"), obligatoire=False) or None
    with _verrou:
        _memoire["code"] = (time.monotonic(), valeur)
    return valeur


def _signer(code_gerant: str, expire: str) -> str:
    return hmac.new(code_gerant.encode(), f"session:{expire}".encode(), hashlib.sha256).hexdigest()


def code_correct(propose: str, attendu: str) -> bool:
    return hmac.compare_digest(propose.strip().encode(), attendu.encode())


def creer_session(code_gerant: str) -> str:
    expire = str(int(time.time()) + DUREE_S)
    return f"{expire}.{_signer(code_gerant, expire)}"


def session_valide(jeton: str | None, code_gerant: str | None) -> bool:
    if not jeton or not code_gerant:
        return False
    expire, _, signature = jeton.partition(".")
    if not (expire.isascii() and expire.isdigit() and signature.isascii()):
        return False
    return hmac.compare_digest(signature, _signer(code_gerant, expire)) \
        and int(expire) > time.time()
