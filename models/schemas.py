"""
models/schemas.py — Schémas Pydantic de l'Agent Marché
=======================================================
Définit le "contrat" JSON entre :
  - L'Agent Marché et n8n
  - L'Agent Marché et l'Agent Hypothèses

Ce fichier est LA source de vérité pour la structure des données.
"""

from datetime import datetime
from typing import Literal, Optional
from pydantic import BaseModel, Field


# ─────────────────────────────────────────────────────────────────────────────
# Modèle d'entrée (reçu depuis n8n / Agent Idéation)
# ─────────────────────────────────────────────────────────────────────────────

class AnalyseRequest(BaseModel):
    """Payload reçu depuis n8n pour déclencher une analyse de marché."""

    session_id: str = Field(
        ...,
        description="Identifiant unique de la session entrepreneur (fourni par n8n).",
        example="sess_20240601_abc123",
    )
    projet: str = Field(
        ...,
        description="Description du projet entrepreneurial.",
        example="Épicerie de quartier spécialisée en produits bio et locaux",
    )
    ville: str = Field(
        ...,
        description="Ville cible au Maroc.",
        example="Tanger",
    )
    secteur: str = Field(
        ...,
        description="Secteur d'activité principal.",
        example="Commerce / Distribution alimentaire",
    )


# ─────────────────────────────────────────────────────────────────────────────
# Sous-modèles de la réponse
# ─────────────────────────────────────────────────────────────────────────────

class AnalyseMarche(BaseModel):
    """Métriques quantitatives calculées par l'analyse."""

    score_saturation: float = Field(
        ...,
        ge=0.0,
        le=100.0,
        description="Score de saturation du marché (0 = vide, 100 = saturé).",
        example=67.5,
    )
    niveau_risque: Literal["Faible", "Modéré", "Élevé"] = Field(
        ...,
        description="Niveau de risque global calculé.",
        example="Modéré",
    )
    taille_marche_estimee: str = Field(
        ...,
        description="Estimation qualitative de la taille du marché.",
        example="Marché local (~200 000 habitants dans la zone cible)",
    )
    tendance: Literal["Croissant", "Stable", "Déclinant"] = Field(
        ...,
        description="Tendance générale du secteur dans la région.",
        example="Croissant",
    )


class Concurrent(BaseModel):
    """Représentation d'un concurrent identifié."""

    nom: str = Field(..., example="Épicerie El Amal")
    type: Literal["Direct", "Indirect"] = Field(..., example="Direct")
    localisation: str = Field(..., example="Boulevard Mohammed V, Tanger")
    points_forts: list[str] = Field(default_factory=list, example=["Prix bas", "Longue ancienneté"])
    points_faibles: list[str] = Field(default_factory=list, example=["Pas de produits bio", "Mauvaise gestion"])


class FourchettesPrix(BaseModel):
    """Fourchette de prix observée sur le marché."""

    min: float = Field(..., example=5.0)
    max: float = Field(..., example=50.0)
    unite: str = Field(default="MAD", example="MAD")


class DonneesHypotheses(BaseModel):
    """
    Données structurées transmises à l'Agent Hypothèses via n8n.
    Permet de calibrer les hypothèses financières de l'entrepreneur.
    """

    fourchette_prix_marche: FourchettesPrix
    nb_concurrents_directs: int = Field(..., ge=0, example=4)
    part_marche_estimee_pct: float = Field(..., ge=0.0, le=100.0, example=3.5)


# ─────────────────────────────────────────────────────────────────────────────
# Modèle de sortie principal (transmis à n8n → Agent Hypothèses)
# ─────────────────────────────────────────────────────────────────────────────

class AnalyseResponse(BaseModel):
    """
    Réponse complète de l'Agent Marché.
    Contrat JSON entre l'Agent Marché, n8n et l'Agent Hypothèses.
    """

    session_id: str = Field(..., description="Identifiant de session (repris de la requête).")
    projet: str = Field(..., description="Description du projet (repris de la requête).")
    ville: str = Field(..., description="Ville cible (repris de la requête).")
    secteur: str = Field(..., description="Secteur d'activité (repris de la requête).")

    analyse_marche: AnalyseMarche = Field(..., description="Métriques quantitatives du marché.")
    concurrents: list[Concurrent] = Field(default_factory=list, description="Liste des concurrents identifiés.")
    opportunites: list[str] = Field(default_factory=list, description="Opportunités de marché identifiées.")
    menaces: list[str] = Field(default_factory=list, description="Menaces et risques identifiés.")
    recommandation_finale: str = Field(..., description="Recommandation synthétique pour l'entrepreneur.")

    donnees_pour_hypotheses: DonneesHypotheses = Field(
        ...,
        description="Données structurées pour calibrer l'Agent Hypothèses.",
    )

    sources: list[str] = Field(default_factory=list, description="Sources documentaires utilisées (PDF, Web).")
    timestamp: str = Field(
        default_factory=lambda: datetime.utcnow().isoformat() + "Z",
        description="Horodatage ISO 8601 de la génération de l'analyse.",
    )
