"""
core/config.py — Configuration centralisée de l'Agent Marché
=============================================================
Toutes les valeurs sont chargées depuis le fichier .env.
Utiliser settings.CHAMP pour accéder à une valeur partout dans le projet.
"""

from pydantic_settings import BaseSettings
from pathlib import Path


class Settings(BaseSettings):
    """Schéma de configuration — toutes les variables d'environnement."""

    # --- LLM (Groq) ---
    GROQ_API_KEY: str = ""
    GROQ_MODEL: str = "llama-3.3-70b-versatile"

    # --- Serveur FastAPI ---
    HOST: str = "0.0.0.0"
    PORT: int = 8000

    # --- Chemins ---
    CHROMA_DIR: str = "./data/chroma_db"
    PDF_DIR: str = "./data/pdfs"
    COLLECTION_NAME: str = "market_knowledge"

    # --- RAG ---
    EMBEDDING_MODEL: str = "sentence-transformers/all-MiniLM-L6-v2"
    TOP_K: int = 6
    CHUNK_SIZE: int = 1000
    CHUNK_OVERLAP: int = 200

    # --- n8n ---
    N8N_WEBHOOK_URL: str = ""

    class Config:
        env_file = ".env"
        env_file_encoding = "utf-8"
        extra = "ignore"


# Instance singleton — importée dans tout le projet via : from core.config import settings
settings = Settings()
