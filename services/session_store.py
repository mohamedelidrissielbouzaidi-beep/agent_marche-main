"""
services/session_store.py — Store en mémoire thread-safe pour les sessions
===========================================================================
Conserve les résultats des analyses pour que n8n puisse les récupérer
via GET /sessions/{session_id} sans relancer le pipeline.

Implémentation : dict Python global + threading.Lock() (production légère).
Pour la production à forte charge → remplacer par Redis.
"""

import logging
import threading
from datetime import datetime, timezone
from typing import Optional

logger = logging.getLogger("agent_marche.session_store")

# ─────────────────────────────────────────────────────────────────────────────
# Store global — dict protégé par un verrou threading
# ─────────────────────────────────────────────────────────────────────────────

_store: dict[str, dict] = {}
_lock = threading.Lock()


# ─────────────────────────────────────────────────────────────────────────────
# API publique
# ─────────────────────────────────────────────────────────────────────────────

def save_session(session_id: str, data: dict) -> None:
    """
    Sauvegarde le résultat d'une analyse dans le store.

    Args:
        session_id: Identifiant unique de la session.
        data:       dict sérialisable (résultat de AnalyseResponse.model_dump()).
    """
    with _lock:
        _store[session_id] = {
            **data,
            "_meta": {
                "saved_at": datetime.now(timezone.utc).isoformat(),
                "session_id": session_id,
            },
        }
    logger.info(f"[SessionStore] Session sauvegardee : {session_id}")


def get_session(session_id: str) -> Optional[dict]:
    """
    Récupère le résultat d'une analyse depuis le store.

    Args:
        session_id: Identifiant de la session.

    Returns:
        dict si la session existe, None sinon.
    """
    with _lock:
        result = _store.get(session_id)

    if result is None:
        logger.warning(f"[SessionStore] Session introuvable : {session_id}")
    else:
        logger.info(f"[SessionStore] Session recuperee : {session_id}")

    return result


def list_sessions() -> list[str]:
    """
    Retourne la liste de tous les session_id en mémoire.

    Returns:
        list[str]: Liste des identifiants de sessions actives.
    """
    with _lock:
        sessions = list(_store.keys())
    logger.info(f"[SessionStore] {len(sessions)} session(s) en memoire.")
    return sessions


def delete_session(session_id: str) -> bool:
    """
    Supprime une session du store.

    Args:
        session_id: Identifiant de la session à supprimer.

    Returns:
        True si la session existait et a été supprimée, False sinon.
    """
    with _lock:
        existed = session_id in _store
        if existed:
            del _store[session_id]

    if existed:
        logger.info(f"[SessionStore] Session supprimee : {session_id}")
    else:
        logger.warning(f"[SessionStore] Suppression : session introuvable : {session_id}")

    return existed
