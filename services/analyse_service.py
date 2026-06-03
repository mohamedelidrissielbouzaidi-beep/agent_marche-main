"""
services/analyse_service.py — Pipeline complet de l'Agent Marché
=================================================================
Orchestre les 5 étapes de l'analyse :
  1. Web Search (DuckDuckGo)
  2. RAG Hybride (ChromaDB + BM25)
  3. Agent Rédacteur (LLM température=0.5)
  4. Agent Critique  (LLM température=0.1 — Self-Correction)
  5. Garde-fou Neuro-Symbolique (Python pur — déterministe)
"""

import logging
from datetime import datetime, timezone

from models.schemas import (
    AnalyseRequest,
    AnalyseResponse,
    AnalyseMarche,
    Concurrent,
    DonneesHypotheses,
    FourchettesPrix,
)
from services.groq_client import call_llm
from services.rag_service import retrieve_context

logger = logging.getLogger("agent_marche.analyse")


# ─────────────────────────────────────────────────────────────────────────────
# Étape 5 — Garde-fou Neuro-Symbolique
# ─────────────────────────────────────────────────────────────────────────────

POPULATIONS: dict[str, int] = {
    "casablanca":  3752000,
    "rabat":        577827,
    "fes":         1150000,
    "marrakech":    928850,
    "tanger":       947952,
    "agadir":       600000,
    "meknes":       835700,
    "oujda":        494252,
    "kenitra":      431282,
    "tetouan":      380787,
    "sale":         890000,
    "default":      300000,
}


def _calcul_saturation_symbolique(
    nb_concurrents: int,
    population_ville: int,
    secteur: str,
) -> dict:
    """
    Calcule le score de saturation et le niveau de risque de façon déterministe.

    Formule :
        densite = nb_concurrents / (population_ville / 10_000)

    Seuils :
        densite > 5  → score = min(1.0, densite / 10), niveau = "Élevé"
        2 ≤ densite ≤ 5 → niveau = "Modéré"
        densite < 2  → niveau = "Faible"

    Returns:
        dict avec "score_saturation" (float 0–100) et "niveau_risque" (str).
    """
    if population_ville <= 0:
        population_ville = POPULATIONS["default"]

    densite = nb_concurrents / (population_ville / 10_000)

    if densite > 5:
        score = min(100.0, round((densite / 10) * 100, 1))
        niveau = "Élevé"
    elif densite >= 2:
        score = round(30 + (densite - 2) * 10, 1)   # 30–50 pour Modéré
        score = min(69.9, score)
        niveau = "Modéré"
    else:
        score = round(densite * 15, 1)               # 0–30 pour Faible
        niveau = "Faible"

    logger.info(
        f"Neuro-Symbolique | concurrents={nb_concurrents} | "
        f"pop={population_ville} | densite={densite:.2f} | "
        f"score={score} | niveau={niveau}"
    )
    return {"score_saturation": score, "niveau_risque": niveau}


def _appliquer_garde_fou(llm_result: dict, ville: str) -> dict:
    """
    Compare le résultat du LLM avec le calcul symbolique.
    Si le LLM est trop optimiste, force les valeurs mathématiques.
    """
    ville_key = ville.lower().strip()
    population = POPULATIONS.get(ville_key, POPULATIONS["default"])
    nb_concurrents = len(llm_result.get("concurrents", []))

    calcul = _calcul_saturation_symbolique(nb_concurrents, population, "")
    llm_niveau = llm_result.get("analyse_marche", {}).get("niveau_risque", "Modéré")

    # Surcharge si le LLM est trop optimiste
    if llm_niveau == "Faible" and calcul["niveau_risque"] == "Élevé":
        logger.warning(
            f"Garde-fou active : LLM dit 'Faible' mais calcul dit 'Eleve'. "
            f"Correction forcee."
        )
        if "analyse_marche" in llm_result:
            llm_result["analyse_marche"]["score_saturation"] = calcul["score_saturation"]
            llm_result["analyse_marche"]["niveau_risque"] = calcul["niveau_risque"]

    return llm_result


# ─────────────────────────────────────────────────────────────────────────────
# Étape 1 — Web Search (DuckDuckGo)
# ─────────────────────────────────────────────────────────────────────────────

def _web_search(secteur: str, ville: str) -> str:
    """
    Effectue 2 recherches DuckDuckGo et retourne les résultats formatés.

    Returns:
        str: Résultats web formatés prêts à injecter dans le prompt LLM.
    """
    try:
        from langchain_community.tools import DuckDuckGoSearchRun
        search = DuckDuckGoSearchRun()

        query_concurrents = f"concurrents {secteur} {ville} Maroc"
        query_tendance    = f"marche {secteur} Maroc tendance 2024"

        logger.info(f"Web Search 1/2 : '{query_concurrents}'")
        res_concurrents = search.run(query_concurrents)

        logger.info(f"Web Search 2/2 : '{query_tendance}'")
        res_tendance = search.run(query_tendance)

        return (
            f"=== Concurrents ({ville}) ===\n{res_concurrents}\n\n"
            f"=== Tendances marche {secteur} Maroc ===\n{res_tendance}"
        )

    except Exception as exc:
        logger.warning(f"Web Search echoue (fallback vide) : {exc}")
        return "(Recherche web indisponible — analyse basee sur les PDFs uniquement)"


# ─────────────────────────────────────────────────────────────────────────────
# Étape 2 — RAG (ChromaDB + BM25)
# ─────────────────────────────────────────────────────────────────────────────

def _rag_search(secteur: str, ville: str) -> str:
    """
    Interroge le RAG hybride (ChromaDB + BM25).
    Retourne une chaîne vide en cas d'absence de base vectorielle (graceful fallback).
    """
    try:
        query = f"{secteur} {ville} marche marocain investissement"
        context = retrieve_context(query)
        logger.info("RAG : contexte documentaire recupere.")
        return context
    except FileNotFoundError:
        logger.warning("RAG : base ChromaDB absente — fallback ignore.")
        return "(Aucune base documentaire chargee — indexez vos PDFs avec scripts/index_pdfs.py)"
    except Exception as exc:
        logger.warning(f"RAG : erreur inattendue — {exc}")
        return "(Contexte documentaire indisponible)"


# ─────────────────────────────────────────────────────────────────────────────
# Schéma JSON injecté dans le prompt (contrat avec l'Agent Hypothèses)
# ─────────────────────────────────────────────────────────────────────────────

_JSON_SCHEMA = """{
  "analyse_marche": {
    "score_saturation": <float 0-100>,
    "niveau_risque": "<Faible | Modéré | Élevé>",
    "taille_marche_estimee": "<string>",
    "tendance": "<Croissant | Stable | Déclinant>"
  },
  "concurrents": [
    {
      "nom": "<string>",
      "type": "<Direct | Indirect>",
      "localisation": "<string — ville marocaine>",
      "points_forts": ["<string>"],
      "points_faibles": ["<string>"]
    }
  ],
  "opportunites": ["<string>"],
  "menaces": ["<string>"],
  "recommandation_finale": "<string>",
  "donnees_pour_hypotheses": {
    "fourchette_prix_marche": {"min": <float>, "max": <float>, "unite": "MAD"},
    "nb_concurrents_directs": <int>,
    "part_marche_estimee_pct": <float 0-100>
  },
  "sources": ["<string>"]
}"""


# ─────────────────────────────────────────────────────────────────────────────
# Étape 3 — Agent Rédacteur
# ─────────────────────────────────────────────────────────────────────────────

_SYSTEM_REDACTEUR = (
    "Tu es un expert en analyse de marché au Maroc. "
    "Tu travailles pour une plateforme d'aide à la création d'entreprise.\n"
    "Tu dois analyser le marché pour un entrepreneur marocain et retourner "
    "UNIQUEMENT un JSON valide, sans texte autour.\n"
    "Toutes les données doivent être réalistes pour le contexte marocain "
    "(prix en MAD, villes marocaines, lois marocaines)."
)


def _etape_redacteur(request: AnalyseRequest, web_results: str, rag_context: str) -> dict:
    """Appelle le LLM Rédacteur (température=0.5) pour produire l'analyse brute."""

    user_prompt = (
        f"Projet : {request.projet}\n"
        f"Ville : {request.ville}\n"
        f"Secteur : {request.secteur}\n\n"
        f"Données web collectées :\n{web_results}\n\n"
        f"Contexte documentaire (PDFs ministériels) :\n{rag_context}\n\n"
        f"Génère une analyse de marché complète selon ce schéma JSON exact :\n"
        f"{_JSON_SCHEMA}"
    )

    logger.info("Etape 3 : Agent Redacteur (LLM temperature=0.5)...")
    result = call_llm(
        system_prompt=_SYSTEM_REDACTEUR,
        user_prompt=user_prompt,
        temperature=0.5,
        json_mode=True,
    )
    logger.info("Agent Redacteur : JSON brut genere.")
    return result


# ─────────────────────────────────────────────────────────────────────────────
# Étape 4 — Agent Critique (Self-Correction)
# ─────────────────────────────────────────────────────────────────────────────

_SYSTEM_CRITIQUE = (
    "Tu es un agent de validation. Tu reçois un JSON d'analyse de marché marocain. "
    "Tu vérifies :\n"
    "1) Les concurrents ont des noms et localisations marocains réalistes.\n"
    "2) Le score_saturation est un float entre 0.0 et 100.0.\n"
    "3) Les prix sont en MAD et cohérents avec le secteur.\n"
    "4) Le niveau_risque est exactement 'Faible', 'Modéré' ou 'Élevé'.\n"
    "Si tout est valide, retourne le JSON identique. "
    "Si une valeur est incorrecte, corrige-la et retourne le JSON corrigé. "
    "Retourne UNIQUEMENT le JSON, sans texte."
)


def _etape_critique(llm_json: dict) -> dict:
    """Appelle le LLM Critique (température=0.1) pour valider et corriger le JSON brut."""
    import json as _json

    user_prompt = _json.dumps(llm_json, ensure_ascii=False, indent=2)

    logger.info("Etape 4 : Agent Critique (LLM temperature=0.1)...")
    try:
        corrected = call_llm(
            system_prompt=_SYSTEM_CRITIQUE,
            user_prompt=user_prompt,
            temperature=0.1,
            json_mode=True,
        )
        logger.info("Agent Critique : JSON valide / corrige.")
        return corrected
    except Exception as exc:
        logger.warning(f"Agent Critique echoue ({exc}) — on conserve le JSON brut.")
        return llm_json


# ─────────────────────────────────────────────────────────────────────────────
# Assemblage du AnalyseResponse Pydantic à partir du dict LLM
# ─────────────────────────────────────────────────────────────────────────────

def _dict_to_response(data: dict, request: AnalyseRequest, session_id: str) -> AnalyseResponse:
    """
    Convertit le dict brut (validé par le Critique) en AnalyseResponse Pydantic.
    Applique des valeurs par défaut sécurisées pour éviter les KeyError.
    """
    am = data.get("analyse_marche", {})
    dph = data.get("donnees_pour_hypotheses", {})
    fp  = dph.get("fourchette_prix_marche", {})

    # Normalisation du score (le LLM peut retourner un float ou un int)
    score_raw = am.get("score_saturation", 50.0)
    # Si le LLM retourne 0–1 au lieu de 0–100, on corrige
    if isinstance(score_raw, float) and score_raw <= 1.0:
        score_raw = round(score_raw * 100, 1)
    score = float(max(0.0, min(100.0, score_raw)))

    # Niveau de risque — valider et normaliser
    niveau_map = {"faible": "Faible", "modéré": "Modéré", "modere": "Modéré", "élevé": "Élevé", "eleve": "Élevé"}
    niveau_raw = str(am.get("niveau_risque", "Modéré")).strip()
    niveau = niveau_map.get(niveau_raw.lower(), niveau_raw)
    if niveau not in ("Faible", "Modéré", "Élevé"):
        niveau = "Modéré"

    # Tendance — valider
    tendance_raw = am.get("tendance", "Stable")
    if tendance_raw not in ("Croissant", "Stable", "Déclinant"):
        tendance_raw = "Stable"

    # Concurrents
    concurrents = [
        Concurrent(
            nom=c.get("nom", "Inconnu"),
            type=c.get("type", "Direct") if c.get("type") in ("Direct", "Indirect") else "Direct",
            localisation=c.get("localisation", request.ville),
            points_forts=c.get("points_forts", []),
            points_faibles=c.get("points_faibles", []),
        )
        for c in data.get("concurrents", [])
    ]

    return AnalyseResponse(
        session_id=session_id,
        projet=request.projet,
        ville=request.ville,
        secteur=request.secteur,
        analyse_marche=AnalyseMarche(
            score_saturation=score,
            niveau_risque=niveau,
            taille_marche_estimee=am.get("taille_marche_estimee", "Non estimée"),
            tendance=tendance_raw,
        ),
        concurrents=concurrents,
        opportunites=data.get("opportunites", []),
        menaces=data.get("menaces", []),
        recommandation_finale=data.get("recommandation_finale", "Analyse non disponible."),
        donnees_pour_hypotheses=DonneesHypotheses(
            fourchette_prix_marche=FourchettesPrix(
                min=float(fp.get("min", 0)),
                max=float(fp.get("max", 0)),
                unite=fp.get("unite", "MAD"),
            ),
            nb_concurrents_directs=int(dph.get("nb_concurrents_directs", len(concurrents))),
            part_marche_estimee_pct=float(dph.get("part_marche_estimee_pct", 0.0)),
        ),
        sources=data.get("sources", []),
        timestamp=datetime.now(timezone.utc).isoformat(),
    )


# ─────────────────────────────────────────────────────────────────────────────
# Fonction principale — Pipeline complet
# ─────────────────────────────────────────────────────────────────────────────

async def analyser_marche(request: AnalyseRequest, session_id: str) -> AnalyseResponse:
    """
    Exécute le pipeline complet en 5 étapes et retourne un AnalyseResponse validé.

    Args:
        request:    Données du projet reçues depuis n8n.
        session_id: UUID généré par le routeur.

    Returns:
        AnalyseResponse: JSON structuré prêt à être transmis à l'Agent Hypothèses.
    """
    logger.info(f"[{session_id}] Debut pipeline | {request.secteur} / {request.ville}")

    # ── Étape 1 : Web Search ────────────────────────────────────────────────
    web_results = _web_search(request.secteur, request.ville)

    # ── Étape 2 : RAG + Fallback Knowledge Base ─────────────────────────────
    rag_context = _rag_search(request.secteur, request.ville)
    
    # Si le RAG est vide ou retourne trop peu d'informations (ex: base non indexée), on injecte le JSON
    # (Un chunk RAG avec métadonnées fait généralement plus de 150 caractères)
    if len(rag_context.strip()) < 150:
        logger.info(f"[{session_id}] RAG insuffisant — Activation du Fallback Knowledge Base JSON")
        from services.rag_service import get_knowledge_fallback
        fallback_data = get_knowledge_fallback(request.secteur, request.ville)
        
        rag_context = (
            "(Données RAG incomplètes ou non indexées. Utilisation de la base de données de référence JSON.)\n\n"
            f"{fallback_data}"
        )
    else:
        logger.info(f"[{session_id}] RAG OK ({len(rag_context)} caractères)")

    # ── Étape 3 : Agent Rédacteur ───────────────────────────────────────────
    llm_brut = _etape_redacteur(request, web_results, rag_context)

    # ── Étape 4 : Agent Critique (Self-Correction) ──────────────────────────
    llm_corrige = _etape_critique(llm_brut)

    # ── Étape 5 : Garde-fou Neuro-Symbolique ────────────────────────────────
    llm_final = _appliquer_garde_fou(llm_corrige, request.ville)

    # ── Assemblage ──────────────────────────────────────────────────────────
    response = _dict_to_response(llm_final, request, session_id)

    logger.info(
        f"[{session_id}] Pipeline termine | "
        f"score={response.analyse_marche.score_saturation} | "
        f"risque={response.analyse_marche.niveau_risque} | "
        f"concurrents={len(response.concurrents)}"
    )
    return response
