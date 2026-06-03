"""
services/groq_client.py — Client Groq réutilisable
====================================================
Encapsule tous les appels à l'API Groq (Llama 3 70B).
Gère le mode JSON, le nettoyage des réponses et les erreurs.
"""

import json
import logging
import re

from groq import Groq

from core.config import settings

logger = logging.getLogger("agent_marche.groq")

# ─────────────────────────────────────────────────────────────────────────────
# Singleton du client Groq — initialisé une seule fois
# ─────────────────────────────────────────────────────────────────────────────
_client: Groq | None = None


def get_groq_client() -> Groq:
    """Retourne le client Groq singleton (lazy initialization)."""
    global _client
    if _client is None:
        if not settings.GROQ_API_KEY:
            raise ValueError(
                "GROQ_API_KEY manquante dans le fichier .env.\n"
                "Obtenez votre clé sur : https://console.groq.com/keys"
            )
        _client = Groq(api_key=settings.GROQ_API_KEY)
        logger.info(f"Client Groq initialise — modele : {settings.GROQ_MODEL}")
    return _client


# ─────────────────────────────────────────────────────────────────────────────
# Helpers
# ─────────────────────────────────────────────────────────────────────────────

def _clean_response(raw: str) -> str:
    """
    Nettoie la réponse brute du LLM :
    - Retire les balises ```json ... ``` ou ``` ... ```
    - Strip les espaces/sauts de ligne superflus
    """
    # Retire les balises de code Markdown
    cleaned = re.sub(r"```(?:json)?\s*", "", raw)
    cleaned = re.sub(r"```\s*$", "", cleaned)
    return cleaned.strip()


def _parse_json_response(raw: str) -> dict:
    """
    Parse le JSON brut du LLM.
    Tente d'extraire un bloc JSON si du texte parasite l'entoure.

    Args:
        raw: Texte brut retourné par l'API Groq.

    Returns:
        dict: Le JSON parsé.

    Raises:
        ValueError: Si aucun JSON valide ne peut être extrait.
    """
    cleaned = _clean_response(raw)

    # Tentative 1 : parse direct
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        pass

    # Tentative 2 : extraction par regex (trouve le premier {...})
    match = re.search(r"\{.*\}", cleaned, re.DOTALL)
    if match:
        try:
            return json.loads(match.group())
        except json.JSONDecodeError:
            pass

    raise ValueError(
        f"Impossible d'extraire un JSON valide de la reponse LLM.\n"
        f"Reponse recue ({len(raw)} chars) :\n{raw[:500]}"
    )


# ─────────────────────────────────────────────────────────────────────────────
# Fonction principale
# ─────────────────────────────────────────────────────────────────────────────

def call_llm(
    system_prompt: str,
    user_prompt: str,
    temperature: float = 0.3,
    json_mode: bool = True,
) -> dict:
    """
    Appelle l'API Groq (Llama 3 70B) et retourne la réponse parsée.

    Args:
        system_prompt: Instruction système définissant le rôle du LLM.
        user_prompt:   Question / contenu à analyser.
        temperature:   Créativité du LLM (0.0 = déterministe, 1.0 = créatif).
        json_mode:     Si True, force response_format={"type": "json_object"}.

    Returns:
        dict: La réponse JSON parsée du LLM.

    Raises:
        ValueError: Si GROQ_API_KEY manquante, quota épuisé, ou JSON invalide.
        groq.APIError: En cas d'erreur réseau ou d'API Groq.
    """
    client = get_groq_client()

    # Construction des kwargs dynamiques
    kwargs: dict = {
        "model": settings.GROQ_MODEL,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user",   "content": user_prompt},
        ],
        "temperature": temperature,
        "max_tokens": 4096,
    }

    # Mode JSON forcé (évite les hallucinations de format)
    if json_mode:
        kwargs["response_format"] = {"type": "json_object"}

    logger.info(
        f"Appel Groq | modele={settings.GROQ_MODEL} | "
        f"temp={temperature} | json_mode={json_mode}"
    )

    response = client.chat.completions.create(**kwargs)
    raw = response.content if hasattr(response, "content") else response.choices[0].message.content

    logger.info(f"Reponse Groq recue — {len(raw)} caracteres.")

    if json_mode:
        return _parse_json_response(raw)

    # Si json_mode=False, on retourne quand même dans un dict simple
    return {"content": raw.strip()}
