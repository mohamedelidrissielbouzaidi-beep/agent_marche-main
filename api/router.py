"""
api/router.py — Endpoints de l'Agent Marché (version n8n-ready)
================================================================

Endpoints :
  GET  /health                          → Santé du service
  POST /analyse                         → Pipeline complet + sauvegarde session
  GET  /schema                          → Contrat JSON de sortie
  GET  /sessions/{session_id}           → Résultat complet d'une session
  GET  /sessions/{session_id}/hypotheses → Données pour l'Agent Hypothèses
  DELETE /sessions/{session_id}         → Supprime une session du store
"""

import logging
import time
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, HTTPException
from fastapi.responses import JSONResponse

from core.config import settings
from models.schemas import AnalyseRequest, AnalyseResponse
from services.session_store import (
    delete_session,
    get_session,
    list_sessions,
    save_session,
)

logger = logging.getLogger("agent_marche.router")

router = APIRouter()


# ─────────────────────────────────────────────────────────────────────────────
# GET /health
# ─────────────────────────────────────────────────────────────────────────────

@router.get(
    "/health",
    tags=["Système"],
    summary="Vérification de l'état de l'agent",
)
def health_check():
    """
    Endpoint de santé utilisé par n8n pour vérifier que l'agent est opérationnel.
    """
    chroma_status = "non disponible"
    nb_chunks = 0
    try:
        from services.rag_service import get_vectorstore
        vs = get_vectorstore()
        nb_chunks = vs._collection.count()
        chroma_status = "ok"
    except Exception:
        pass

    return {
        "status": "ok",
        "agent": "marche",
        "version": "2.0.0",
        "llm": settings.GROQ_MODEL,
        "sessions_en_memoire": len(list_sessions()),
        "rag": {
            "chroma_db": chroma_status,
            "chunks_indexes": nb_chunks,
            "retrieval": "hybride (BM25 + Semantique)",
        },
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }


# ─────────────────────────────────────────────────────────────────────────────
# POST /analyse
# ─────────────────────────────────────────────────────────────────────────────

@router.post(
    "/analyse",
    response_model=AnalyseResponse,
    tags=["Analyse de Marché"],
    summary="Pipeline complet d'analyse de marché",
)
async def analyse_marche(request: AnalyseRequest):
    """
    Pipeline complet en 5 étapes.
    Après succès, sauvegarde automatiquement le résultat dans le session_store.

    Reçoit : AnalyseRequest depuis n8n / Agent Idéation.
    Retourne : AnalyseResponse vers n8n → Agent Hypothèses.
    """
    session_id = request.session_id or str(uuid.uuid4())

    logger.info("=" * 60)
    logger.info(f"[{session_id}] NOUVELLE ANALYSE")
    logger.info(f"  Projet  : {request.projet}")
    logger.info(f"  Ville   : {request.ville}")
    logger.info(f"  Secteur : {request.secteur}")
    logger.info("=" * 60)

    start = time.perf_counter()

    try:
        from services.analyse_service import analyser_marche

        result: AnalyseResponse = await analyser_marche(request, session_id)

        # ── Sauvegarde automatique dans le session_store ─────────────────────
        save_session(session_id, result.model_dump())

        duree = round(time.perf_counter() - start, 2)
        logger.info(f"[{session_id}] Analyse terminee en {duree}s — session sauvegardee.")

        return result

    except ValueError as exc:
        duree = round(time.perf_counter() - start, 2)
        logger.error(f"[{session_id}] ValueError apres {duree}s : {exc}")
        return JSONResponse(
            status_code=500,
            content={
                "status": "error",
                "session_id": session_id,
                "type": "ValueError",
                "message": str(exc),
                "duree_secondes": duree,
            },
        )

    except Exception as exc:
        duree = round(time.perf_counter() - start, 2)
        logger.exception(f"[{session_id}] Erreur inattendue apres {duree}s : {exc}")
        return JSONResponse(
            status_code=500,
            content={
                "status": "error",
                "session_id": session_id,
                "type": type(exc).__name__,
                "message": f"Erreur interne : {str(exc)}",
                "duree_secondes": duree,
                "hint": (
                    "Verifiez GROQ_API_KEY dans .env "
                    "et que le service Groq est accessible."
                ),
            },
        )


# ─────────────────────────────────────────────────────────────────────────────
# GET /sessions/{session_id}
# ─────────────────────────────────────────────────────────────────────────────

@router.get(
    "/sessions/{session_id}",
    tags=["Sessions"],
    summary="Résultat complet d'une analyse déjà effectuée",
)
def get_session_result(session_id: str):
    """
    Retourne le résultat complet d'une analyse précédemment sauvegardée.
    Utilisé par n8n pour récupérer un résultat sans relancer le pipeline.

    Args:
        session_id: Identifiant unique retourné par POST /analyse.

    Returns:
        dict: AnalyseResponse sérialisée + métadonnées de session.

    Raises:
        HTTP 404: Si la session est introuvable en mémoire.
    """
    data = get_session(session_id)

    if data is None:
        raise HTTPException(
            status_code=404,
            detail={
                "error": "Session introuvable",
                "session_id": session_id,
                "hint": (
                    "La session n'existe pas ou a été supprimée. "
                    "Relancez une analyse via POST /analyse."
                ),
            },
        )

    return data


# ─────────────────────────────────────────────────────────────────────────────
# GET /sessions/{session_id}/hypotheses
# ─────────────────────────────────────────────────────────────────────────────

@router.get(
    "/sessions/{session_id}/hypotheses",
    tags=["Sessions"],
    summary="Données formatées pour l'Agent Hypothèses (via n8n)",
)
def get_hypotheses_data(session_id: str):
    """
    Retourne uniquement les données nécessaires à l'Agent Hypothèses.
    n8n appellera cet endpoint pour transmettre les données au prochain agent.

    Format de réponse :
    {
        "session_id": "...",
        "pour_agent_hypotheses": {
            "score_saturation": float,
            "niveau_risque": "Faible | Modéré | Élevé",
            "nb_concurrents_directs": int,
            "fourchette_prix_marche": {"min": float, "max": float, "unite": "MAD"},
            "part_marche_estimee_pct": float,
            "tendance": "Croissant | Stable | Déclinant",
            "ville": str,
            "secteur": str
        }
    }

    Raises:
        HTTP 404: Si la session est introuvable.
    """
    data = get_session(session_id)

    if data is None:
        raise HTTPException(
            status_code=404,
            detail={
                "error": "Session introuvable pour l'Agent Hypothèses",
                "session_id": session_id,
                "hint": "Lancez d'abord POST /analyse pour créer la session.",
            },
        )

    # Extraction ciblée des sous-objets utiles à l'Agent Hypothèses
    analyse = data.get("analyse_marche", {})
    dph     = data.get("donnees_pour_hypotheses", {})
    fp      = dph.get("fourchette_prix_marche", {})

    return {
        "session_id": session_id,
        "pour_agent_hypotheses": {
            # Métriques de marché (pour calibrer les estimations financières)
            "score_saturation":      analyse.get("score_saturation", 0.0),
            "niveau_risque":         analyse.get("niveau_risque", "Inconnu"),
            "tendance":              analyse.get("tendance", "Stable"),
            "taille_marche_estimee": analyse.get("taille_marche_estimee", ""),
            # Données financières (fourchettes de prix observées)
            "nb_concurrents_directs":  dph.get("nb_concurrents_directs", 0),
            "part_marche_estimee_pct": dph.get("part_marche_estimee_pct", 0.0),
            "fourchette_prix_marche": {
                "min":   fp.get("min", 0),
                "max":   fp.get("max", 0),
                "unite": fp.get("unite", "MAD"),
            },
            # Contexte géographique / secteur
            "ville":   data.get("ville", ""),
            "secteur": data.get("secteur", ""),
        },
        "_meta": {
            "source_agent": "agent_marche",
            "version":      "2.0.0",
            "timestamp":    datetime.now(timezone.utc).isoformat(),
        },
    }


# ─────────────────────────────────────────────────────────────────────────────
# DELETE /sessions/{session_id}
# ─────────────────────────────────────────────────────────────────────────────

@router.delete(
    "/sessions/{session_id}",
    tags=["Sessions"],
    summary="Supprime une session du store en mémoire",
)
def remove_session(session_id: str):
    """
    Supprime une session du store.
    Appelé par n8n en fin de workflow pour libérer la mémoire.

    Args:
        session_id: Identifiant de la session à supprimer.

    Returns:
        {"deleted": true, "session_id": "..."}

    Raises:
        HTTP 404: Si la session est introuvable.
    """
    deleted = delete_session(session_id)

    if not deleted:
        raise HTTPException(
            status_code=404,
            detail={
                "error": "Session introuvable",
                "session_id": session_id,
            },
        )

    return {
        "deleted": True,
        "session_id": session_id,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }


# ─────────────────────────────────────────────────────────────────────────────
# GET /schema
# ─────────────────────────────────────────────────────────────────────────────

@router.get(
    "/schema",
    tags=["Documentation"],
    summary="Contrat JSON de sortie (pour n8n et Agent Hypothèses)",
)
def get_output_schema():
    """
    Retourne le schéma JSON complet et un exemple réaliste.
    Utilisé par n8n pour configurer les nœuds du workflow.
    """
    return {
        "description": (
            "Schema de sortie de l'Agent Marche. "
            "Ce JSON est transmis par n8n a l'Agent Hypotheses."
        ),
        "endpoints_n8n": {
            "lancer_analyse":          "POST /analyse",
            "recuperer_resultat":      "GET  /sessions/{session_id}",
            "donnees_hypotheses":      "GET  /sessions/{session_id}/hypotheses",
            "liberer_session":         "DELETE /sessions/{session_id}",
        },
        "schema_analyse_response": {
            "session_id":    "string",
            "projet":        "string",
            "ville":         "string",
            "secteur":       "string",
            "analyse_marche": {
                "score_saturation":      "float [0.0-100.0]",
                "niveau_risque":         "Faible | Modéré | Élevé",
                "taille_marche_estimee": "string",
                "tendance":              "Croissant | Stable | Déclinant",
            },
            "concurrents": [
                {
                    "nom":          "string",
                    "type":         "Direct | Indirect",
                    "localisation": "string",
                    "points_forts": ["string"],
                    "points_faibles": ["string"],
                }
            ],
            "opportunites":          ["string"],
            "menaces":               ["string"],
            "recommandation_finale": "string",
            "donnees_pour_hypotheses": {
                "fourchette_prix_marche": {"min": "float", "max": "float", "unite": "MAD"},
                "nb_concurrents_directs":  "int",
                "part_marche_estimee_pct": "float [0.0-100.0]",
            },
            "sources":   ["string"],
            "timestamp": "string ISO 8601",
        },
    }
