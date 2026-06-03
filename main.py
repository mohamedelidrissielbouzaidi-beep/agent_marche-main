"""
main.py — Point d'entrée de l'Agent Marché (version n8n-ready)
===============================================================
Agent 2/3 — Plateforme CréaMaroc
Orchestré par n8n : Idéation → Agent Marché → Agent Hypothèses

Nouveautés v2.0 :
  - CORS configuré pour n8n (allow_origins, allow_methods, allow_headers)
  - Header X-Agent: marche-v1 ajouté à toutes les réponses
  - Session store initialisé au démarrage

Usage :
  uvicorn main:app --host 0.0.0.0 --port 8000 --reload
"""

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware

from api.router import router
from core.config import settings

# ─────────────────────────────────────────────────────────────────────────────
# Logging
# ─────────────────────────────────────────────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger("agent_marche")


# ─────────────────────────────────────────────────────────────────────────────
# Lifecycle — Chargement des ressources lourdes au démarrage
# ─────────────────────────────────────────────────────────────────────────────
@asynccontextmanager
async def lifespan(app: FastAPI):
    """Initialise le RAG (ChromaDB + BM25) une seule fois au démarrage."""
    logger.info("=" * 60)
    logger.info("  Agent Marche v2.0 — Demarrage (n8n-ready)")
    logger.info("=" * 60)
    logger.info(f"  LLM    : {settings.GROQ_MODEL}")
    logger.info(f"  Host   : {settings.HOST}:{settings.PORT}")

    try:
        from services.rag_service import get_ensemble_retriever
        get_ensemble_retriever()
        logger.info("  RAG    : ChromaDB + BM25 prets.")
    except FileNotFoundError:
        logger.warning(
            "  RAG    : Base ChromaDB absente — "
            "lancez : python scripts/index_pdfs.py"
        )
    except Exception as exc:
        logger.error(f"  RAG    : Erreur initialisation — {exc}")

    logger.info("  Status : Pret a recevoir les workflows n8n.")
    logger.info("=" * 60)

    yield  # L'application tourne ici

    logger.info("Agent Marche — Arret.")


# ─────────────────────────────────────────────────────────────────────────────
# Application FastAPI
# ─────────────────────────────────────────────────────────────────────────────
app = FastAPI(
    title="Agent Marche — Plateforme CreaMaroc",
    description=(
        "Agent IA d'analyse de marché pour la création d'entreprise au Maroc.\n\n"
        "**Pipeline n8n :** Idéation → **Agent Marché** → Agent Hypothèses\n\n"
        "**Stack :** Groq Llama 3 70B | LangChain RAG Hybride | ChromaDB + BM25 | DuckDuckGo"
    ),
    version="2.0.0",
    lifespan=lifespan,
    docs_url="/docs",
    redoc_url="/redoc",
)


# ─────────────────────────────────────────────────────────────────────────────
# Middleware — CORS pour n8n
# ─────────────────────────────────────────────────────────────────────────────
app.add_middleware(
    CORSMiddleware,
    # En développement : autoriser toutes les origines
    # En production : remplacer "*" par l'URL de votre instance n8n
    # ex: allow_origins=["http://localhost:5678", "https://n8n.mondomaine.com"]
    allow_origins=["*"],
    allow_credentials=False,   # False obligatoire quand allow_origins=["*"]
    allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "Authorization", "X-Session-ID"],
    expose_headers=["X-Agent", "X-Session-ID"],
)


# ─────────────────────────────────────────────────────────────────────────────
# Middleware — Header X-Agent sur toutes les réponses
# ─────────────────────────────────────────────────────────────────────────────
@app.middleware("http")
async def add_agent_header(request: Request, call_next) -> Response:
    """
    Ajoute le header X-Agent: marche-v1 à toutes les réponses.
    Permet à n8n d'identifier la source dans ses logs et ses conditions.
    """
    response = await call_next(request)
    response.headers["X-Agent"] = "marche-v1"
    return response


# ─────────────────────────────────────────────────────────────────────────────
# Routeur
# ─────────────────────────────────────────────────────────────────────────────
app.include_router(router)


# ─────────────────────────────────────────────────────────────────────────────
# Lancement direct (dev)
# ─────────────────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        "main:app",
        host=settings.HOST,
        port=settings.PORT,
        reload=True,
        log_level="info",
    )
