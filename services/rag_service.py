"""
services/rag_service.py — Recherche documentaire hybride + Fallback statique
===========================================================================
Intègre ChromaDB (recherche sémantique), BM25 (recherche par mots-clés)
et un fallback déterministe sur JSON (si base vide ou secteur mal couvert).
"""

import json
import logging
import unicodedata
from pathlib import Path

from langchain_community.embeddings import HuggingFaceEmbeddings
from langchain_community.retrievers import BM25Retriever
from langchain_community.vectorstores import Chroma
from langchain.retrievers import EnsembleRetriever

from core.config import settings

logger = logging.getLogger("agent_marche.rag")

# ─────────────────────────────────────────────────────────────────────────────
# Globals (Singletons)
# ─────────────────────────────────────────────────────────────────────────────
_embeddings: HuggingFaceEmbeddings | None = None
_vectorstore: Chroma | None = None
_bm25_retriever: BM25Retriever | None = None
_ensemble_retriever: EnsembleRetriever | None = None
_knowledge_base: dict | None = None


# ─────────────────────────────────────────────────────────────────────────────
# Fallback Statique JSON (knowledge_base.json)
# ─────────────────────────────────────────────────────────────────────────────

def _load_knowledge_base() -> dict:
    """Charge le JSON de fallback statique."""
    global _knowledge_base
    if _knowledge_base is None:
        kb_path = Path("data/knowledge_base.json")
        try:
            if kb_path.exists():
                with open(kb_path, "r", encoding="utf-8") as f:
                    _knowledge_base = json.load(f)
                logger.info(f"Fallback : knowledge_base.json charge avec succes.")
            else:
                logger.warning(f"Fallback : {kb_path} introuvable.")
                _knowledge_base = {"secteurs": {}, "villes_maroc": {}}
        except Exception as exc:
            logger.error(f"Fallback : erreur lecture JSON ({exc}).")
            _knowledge_base = {"secteurs": {}, "villes_maroc": {}}
    return _knowledge_base


def _normalize_string(text: str) -> str:
    """Supprime les accents, espaces et met en minuscules pour la correspondance."""
    text = unicodedata.normalize("NFD", text.strip())
    text = "".join(c for c in text if unicodedata.category(c) != "Mn")
    text = text.lower().replace(" ", "_").replace("-", "_")
    return text


def _find_best_match(query: str, options: list[str]) -> str | None:
    """Trouve la clé la plus proche (matching partiel)."""
    q_norm = _normalize_string(query)
    for opt in options:
        opt_norm = _normalize_string(opt)
        if q_norm in opt_norm or opt_norm in q_norm:
            return opt
    return None


def get_knowledge_fallback(secteur: str, ville: str) -> str:
    """
    Cherche les données de référence du secteur et de la ville dans le JSON statique.
    Retourne un texte formaté prêt à être injecté dans le prompt du LLM.

    Args:
        secteur: Le secteur d'activité (ex: "Commerce alimentaire").
        ville:   La ville (ex: "Tanger").

    Returns:
        str: Texte formaté avec les données, ou un texte générique par défaut.
    """
    kb = _load_knowledge_base()

    # ── 1. Recherche Secteur ─────────────────────────────────────────────────
    secteurs_dispos = list(kb.get("secteurs", {}).keys())
    secteur_cle = _find_best_match(secteur, secteurs_dispos)

    texte_secteur = ""
    if secteur_cle and secteur_cle in kb["secteurs"]:
        s = kb["secteurs"][secteur_cle]
        prix = s.get("prix_reference", {})
        regs = s.get("reglementation", [])

        texte_secteur = (
            f"=== DONNEES DE REFERENCE MAROC ===\n"
            f"Secteur : {secteur_cle.replace('_', ' ').title()}\n"
            f"Tendance nationale 2024 : {s.get('tendance_2024', 'Inconnue')}\n"
            f"Acteurs majeurs : {', '.join(s.get('acteurs_majeurs_maroc', []))[:150]}...\n"
            f"Prix de reference : {prix.get('min')}-{prix.get('max')} {prix.get('unite')}\n"
            f"Reglementation : {', '.join(regs[:3])}\n"
            f"Seuil de rentabilite moyen : {s.get('seuil_rentabilite_moyen_mois')} mois\n"
            f"Concurrents moyens par quartier : {s.get('nb_moyen_concurrents_par_quartier')}\n\n"
        )
    else:
        # Fallback générique si secteur introuvable
        texte_secteur = (
            f"=== DONNEES DE REFERENCE MAROC ===\n"
            f"Secteur : {secteur} (Donnees specifiques non indexees)\n"
            f"Tendance nationale 2024 : A evaluer selon contexte\n"
            f"Note : Adaptez les prix et la concurrence au marche local.\n\n"
        )

    # ── 2. Recherche Ville ───────────────────────────────────────────────────
    villes_dispos = list(kb.get("villes_maroc", {}).keys())
    ville_cle = _find_best_match(ville, villes_dispos)

    texte_ville = ""
    if ville_cle and ville_cle in kb["villes_maroc"]:
        v = kb["villes_maroc"][ville_cle]
        texte_ville = (
            f"Ville : {ville_cle.title()}\n"
            f"Population : {v.get('population'):,} habitants\n"
            f"Pouvoir d'achat index : {v.get('pouvoir_achat_index')}/1.0\n"
            f"Secteurs dynamiques : {', '.join(v.get('secteurs_dynamiques', []))}\n"
            f"===\n"
        )
    else:
        # Fallback générique si ville introuvable
        texte_ville = (
            f"Ville : {ville}\n"
            f"Population : Ville marocaine standard\n"
            f"Note : Prendre en compte le pouvoir d'achat local moyen.\n"
            f"===\n"
        )

    logger.info(
        f"Fallback JSON utilise | secteur_match={secteur_cle or 'aucun'} | "
        f"ville_match={ville_cle or 'aucun'}"
    )

    return texte_secteur + texte_ville


# ─────────────────────────────────────────────────────────────────────────────
# Initialisation ChromaDB et Modèles
# ─────────────────────────────────────────────────────────────────────────────

def get_embeddings() -> HuggingFaceEmbeddings:
    global _embeddings
    if _embeddings is None:
        _embeddings = HuggingFaceEmbeddings(
            model_name=settings.EMBEDDING_MODEL,
            model_kwargs={"device": "cpu"},
            encode_kwargs={"normalize_embeddings": True},
        )
        logger.info(f"Embeddings initialises : {settings.EMBEDDING_MODEL}")
    return _embeddings


def get_vectorstore() -> Chroma:
    global _vectorstore
    if _vectorstore is None:
        chroma_path = Path(settings.CHROMA_DIR)
        if not chroma_path.exists():
            raise FileNotFoundError(
                f"Base ChromaDB introuvable : {chroma_path}. "
                f"Lancez scripts/index_pdfs.py d'abord."
            )

        _vectorstore = Chroma(
            persist_directory=str(chroma_path),
            embedding_function=get_embeddings(),
            collection_name=settings.COLLECTION_NAME,
        )
        logger.info(f"ChromaDB charge — collection: {settings.COLLECTION_NAME}")
    return _vectorstore


def get_ensemble_retriever() -> EnsembleRetriever:
    global _ensemble_retriever, _bm25_retriever
    if _ensemble_retriever is None:
        # Initialisation ChromaDB Retriever
        vs = get_vectorstore()
        chroma_retriever = vs.as_retriever(search_kwargs={"k": settings.TOP_K_RESULTS})

        # Extraction de tous les documents pour initialiser BM25
        # (Nécessaire car BM25 construit son index en mémoire)
        docs = vs.get()
        documents = []
        if docs and "documents" in docs:
            from langchain.schema import Document
            # vs.get() renvoie un dict avec "documents", "metadatas", "ids"
            for txt, meta in zip(docs["documents"], docs["metadatas"]):
                documents.append(Document(page_content=txt, metadata=meta))

        if not documents:
            raise ValueError("ChromaDB est vide. Impossible de creer le retriever hybride.")

        # Initialisation BM25 Retriever
        _bm25_retriever = BM25Retriever.from_documents(documents)
        _bm25_retriever.k = settings.TOP_K_RESULTS

        # Combinaison Hybride : 50% Sémantique (Chroma) / 50% Mots-clés (BM25)
        _ensemble_retriever = EnsembleRetriever(
            retrievers=[chroma_retriever, _bm25_retriever],
            weights=[0.5, 0.5],
        )
        logger.info(f"EnsembleRetriever (Chroma + BM25) initialise avec {len(documents)} docs.")

    return _ensemble_retriever


# ─────────────────────────────────────────────────────────────────────────────
# Fonction d'interrogation du RAG
# ─────────────────────────────────────────────────────────────────────────────

def retrieve_context(query: str) -> str:
    """
    Interroge le RAG hybride et retourne les textes concaténés.
    Retourne une chaîne vide si le RAG échoue, pour déclencher le fallback proprement.
    """
    try:
        retriever = get_ensemble_retriever()
        docs = retriever.invoke(query)

        if not docs:
            logger.info("RAG: aucun document trouve.")
            return ""

        context_parts = []
        for d in docs:
            source = d.metadata.get("source", "Inconnu")
            page = d.metadata.get("page", "?")
            secteur = d.metadata.get("secteur_detecte", "Général")
            context_parts.append(
                f"[Source: {source} | Page: {page} | Secteur: {secteur}]\n"
                f"{d.page_content.strip()}"
            )

        context_final = "\n\n".join(context_parts)
        logger.info(f"RAG: {len(docs)} documents recuperes.")
        return context_final

    except Exception as exc:
        logger.warning(f"Erreur lors de l'interrogation du RAG : {exc}")
        return ""
