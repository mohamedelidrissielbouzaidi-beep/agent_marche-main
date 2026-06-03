"""
scripts/index_pdfs.py — Indexation des PDFs dans ChromaDB (version améliorée)
==============================================================================
Lit tous les PDFs de data/pdfs/, nettoie le texte, détecte le secteur,
génère les embeddings et persiste dans ChromaDB.

Usage :
    python scripts/index_pdfs.py

Métadonnées ajoutées par chunk :
    - source          : nom du fichier PDF
    - page            : numéro de la page
    - secteur_detecte : détecté automatiquement par mots-clés
"""

import json
import os
import re
import sys
from pathlib import Path

# Ajouter la racine du projet au path Python
sys.path.insert(0, str(Path(__file__).parent.parent))

from langchain_community.document_loaders import PyPDFDirectoryLoader
from langchain_text_splitters import RecursiveCharacterTextSplitter
from langchain_community.embeddings import HuggingFaceEmbeddings
from langchain_community.vectorstores import Chroma
from core.config import settings


# ─────────────────────────────────────────────────────────────────────────────
# Détection automatique du secteur
# ─────────────────────────────────────────────────────────────────────────────

SECTEUR_KEYWORDS: dict[str, list[str]] = {
    "commerce": [
        "commerce", "vente", "distribution", "épicerie", "supermarché",
        "détail", "gros", "approvisionnement", "stock", "chiffre d'affaires",
        "client", "achat", "marchandise"
    ],
    "restauration": [
        "restaurant", "café", "restauration", "cuisine", "alimentation",
        "menu", "repas", "nourriture", "plat", "livraison repas", "fast-food",
        "snack", "traiteur", "hôtellerie"
    ],
    "services": [
        "service", "prestation", "conseil", "informatique", "numérique",
        "digital", "logiciel", "développement", "marketing", "communication",
        "formation", "éducation", "santé", "nettoyage", "gardiennage"
    ],
    "industrie": [
        "industrie", "fabrication", "production", "usine", "manufactur",
        "assemblage", "export", "industriel", "zone industrielle", "automotive",
        "textile", "chimie", "métallurgie"
    ],
    "agriculture": [
        "agriculture", "agricole", "culture", "élevage", "irrigation",
        "récolte", "plantation", "céréale", "légume", "fruit", "olives",
        "agrumes", "génération green", "plan maroc vert"
    ],
    "tourisme": [
        "tourisme", "touriste", "hôtel", "riad", "hébergement", "voyage",
        "excursion", "patrimoine", "monument", "médina", "site historique",
        "hammam", "spa", "guide touristique"
    ],
    "autre": []
}


def detecter_secteur(texte: str) -> str:
    """
    Détecte automatiquement le secteur économique d'un chunk de texte
    en comptant les occurrences de mots-clés par catégorie.

    Args:
        texte: Contenu textuel du chunk.

    Returns:
        str: Nom du secteur détecté parmi les clés de SECTEUR_KEYWORDS.
    """
    texte_lower = texte.lower()
    scores: dict[str, int] = {secteur: 0 for secteur in SECTEUR_KEYWORDS}

    for secteur, keywords in SECTEUR_KEYWORDS.items():
        if secteur == "autre":
            continue
        for kw in keywords:
            scores[secteur] += texte_lower.count(kw)

    meilleur = max(scores, key=lambda s: scores[s])
    return meilleur if scores[meilleur] > 0 else "autre"


# ─────────────────────────────────────────────────────────────────────────────
# Nettoyage du texte
# ─────────────────────────────────────────────────────────────────────────────

def nettoyer_texte(texte: str) -> str:
    """
    Nettoie un chunk de texte brut extrait d'un PDF :
    - Supprime les caractères de contrôle et non imprimables
    - Normalise les sauts de ligne et espaces multiples
    - Retire les artefacts courants des PDFs (numéros de page isolés, etc.)

    Args:
        texte: Texte brut du PDF.

    Returns:
        str: Texte nettoyé.
    """
    # Supprimer les caractères de contrôle (sauf \n et \t)
    texte = re.sub(r"[\x00-\x08\x0b-\x0c\x0e-\x1f\x7f]", "", texte)

    # Remplacer les tirets de césure (trait d'union en fin de ligne)
    texte = re.sub(r"-\n(\w)", r"\1", texte)

    # Normaliser les sauts de ligne multiples
    texte = re.sub(r"\n{3,}", "\n\n", texte)

    # Supprimer les espaces en début/fin de chaque ligne
    lignes = [ligne.strip() for ligne in texte.split("\n")]
    texte = "\n".join(lignes)

    # Supprimer les doubles espaces
    texte = re.sub(r" {2,}", " ", texte)

    # Supprimer les lignes qui ne contiennent que des chiffres (numéros de page)
    texte = re.sub(r"^\s*\d+\s*$", "", texte, flags=re.MULTILINE)

    return texte.strip()


# ─────────────────────────────────────────────────────────────────────────────
# Barre de progression simple (sans dépendances externes)
# ─────────────────────────────────────────────────────────────────────────────

def _barre_progression(actuel: int, total: int, largeur: int = 40, label: str = "") -> None:
    """
    Affiche une barre de progression dans le terminal.

    Args:
        actuel:  Valeur courante.
        total:   Valeur maximale.
        largeur: Largeur de la barre en caractères.
        label:   Texte affiché après la barre.
    """
    pct = actuel / total if total > 0 else 1.0
    nb_rempli = int(pct * largeur)
    barre = "█" * nb_rempli + "░" * (largeur - nb_rempli)
    print(f"\r  [{barre}] {pct * 100:5.1f}%  {label:<30}", end="", flush=True)
    if actuel >= total:
        print()  # Saut de ligne final


# ─────────────────────────────────────────────────────────────────────────────
# Script principal
# ─────────────────────────────────────────────────────────────────────────────

def main():
    print("=" * 60)
    print("  Agent Marche — Indexation des documents PDF")
    print("=" * 60)

    # ── 1. Vérifier le dossier PDF ──────────────────────────────
    pdf_path = Path(settings.PDF_DIR)
    pdf_path.mkdir(parents=True, exist_ok=True)

    pdf_files = list(pdf_path.glob("*.pdf"))
    if not pdf_files:
        print(f"\nAucun PDF dans : {pdf_path.resolve()}")
        print("Placez vos PDFs dans ce dossier et relancez le script.")
        print("\nSuggestions de PDFs a telecharger :")
        print("  - Rapport HCP Comptes Regionaux 2023")
        print("  - Rapport Annuel Bank Al-Maghrib 2023")
        print("  - Guide de l'investisseur CRI (par ville)")
        print("  - Plan Acceleration Industrielle Maroc")
        print("  - Strategie Generation Green 2020-2030")
        sys.exit(0)

    print(f"\nDossier : {pdf_path.resolve()}")
    print(f"{len(pdf_files)} fichier(s) PDF trouve(s) :")
    for f in pdf_files:
        print(f"  - {f.name} ({f.stat().st_size / 1024 / 1024:.1f} Mo)")

    # ── 2. Charger les PDFs ──────────────────────────────────────
    print(f"\nChargement des PDFs en cours...")
    loader = PyPDFDirectoryLoader(str(pdf_path))
    documents = loader.load()
    nb_pages = len(documents)
    print(f"  {nb_pages} page(s) extraite(s).")

    if not documents:
        print("Aucune page extraite — PDFs peut-etre proteges ou images.")
        sys.exit(1)

    # ── 3. Nettoyage du texte + découpage en chunks ──────────────
    print(f"\nNettoyage et decoupe (chunk={settings.CHUNK_SIZE}, overlap={settings.CHUNK_OVERLAP})...")

    splitter = RecursiveCharacterTextSplitter(
        chunk_size=settings.CHUNK_SIZE,
        chunk_overlap=settings.CHUNK_OVERLAP,
        separators=["\n\n", "\n", ". ", " ", ""],
        length_function=len,
    )

    # Nettoyer chaque page avant le découpage
    for i, doc in enumerate(documents):
        doc.page_content = nettoyer_texte(doc.page_content)

    chunks_bruts = splitter.split_documents(documents)

    # Filtrer les chunks trop courts (bruit)
    chunks = [c for c in chunks_bruts if len(c.page_content.strip()) > 50]
    print(f"  {len(chunks_bruts)} chunk(s) crees — {len(chunks)} conserves (> 50 chars).")

    # ── 4. Enrichissement des métadonnées ───────────────────────
    print(f"\nDetection automatique des secteurs par chunk...")
    compteurs_secteurs: dict[str, int] = {}

    for i, chunk in enumerate(chunks):
        secteur = detecter_secteur(chunk.page_content)
        source  = Path(chunk.metadata.get("source", "inconnu")).name
        page    = chunk.metadata.get("page", 0)

        # Écraser les métadonnées avec les données enrichies
        chunk.metadata = {
            "source":          source,
            "page":            page,
            "secteur_detecte": secteur,
        }
        compteurs_secteurs[secteur] = compteurs_secteurs.get(secteur, 0) + 1

        _barre_progression(i + 1, len(chunks), label=f"{source[:25]}...")

    print("\n  Repartition des secteurs detectes :")
    for secteur, nb in sorted(compteurs_secteurs.items(), key=lambda x: -x[1]):
        print(f"    {secteur:<20} : {nb:>4} chunk(s)")

    # ── 5. Génération des embeddings + stockage ChromaDB ─────────
    print(f"\nGeneration des embeddings ({settings.EMBEDDING_MODEL})...")
    print("  (Premier lancement : telechargement du modele ~80 Mo)")

    embeddings = HuggingFaceEmbeddings(
        model_name=settings.EMBEDDING_MODEL,
        model_kwargs={"device": "cpu"},
        encode_kwargs={"normalize_embeddings": True},
    )

    chroma_path = Path(settings.CHROMA_DIR)
    chroma_path.mkdir(parents=True, exist_ok=True)

    print(f"\nStockage dans ChromaDB ({chroma_path.resolve()})...")

    # Indexation par lots pour afficher la progression
    BATCH_SIZE = 100
    nb_batches = (len(chunks) + BATCH_SIZE - 1) // BATCH_SIZE
    vectorstore = None

    for i in range(nb_batches):
        debut = i * BATCH_SIZE
        fin   = min(debut + BATCH_SIZE, len(chunks))
        batch = chunks[debut:fin]

        _barre_progression(fin, len(chunks), label=f"Batch {i+1}/{nb_batches}")

        if vectorstore is None:
            vectorstore = Chroma.from_documents(
                documents=batch,
                embedding=embeddings,
                persist_directory=str(chroma_path),
                collection_name=settings.COLLECTION_NAME,
            )
        else:
            vectorstore.add_documents(batch)

    print()

    # ── 6. Résumé final ──────────────────────────────────────────
    total_stored = vectorstore._collection.count() if vectorstore else 0

    resume = {
        "fichiers_traites": len(pdf_files),
        "pages_extraites": nb_pages,
        "chunks_crees": len(chunks),
        "collection_chroma": settings.COLLECTION_NAME,
        "chroma_path": str(chroma_path.resolve()),
        "secteurs_detectes": compteurs_secteurs,
    }

    print("\n" + "=" * 60)
    print("  INDEXATION TERMINEE AVEC SUCCES")
    print("=" * 60)
    print(f"  Fichiers traites  : {resume['fichiers_traites']}")
    print(f"  Pages extraites   : {resume['pages_extraites']}")
    print(f"  Chunks conserves  : {resume['chunks_crees']}")
    print(f"  Vecteurs stockes  : {total_stored}")
    print(f"  Collection Chroma : {resume['collection_chroma']}")
    print(f"  Base persistee    : {resume['chroma_path']}")
    print()
    print("  Prochaine etape :")
    print("    uvicorn main:app --host 0.0.0.0 --port 8000 --reload")
    print("=" * 60)

    return resume


if __name__ == "__main__":
    main()
