# Agent Marché v2 — Plateforme CréaMaroc
# =======================================
# Agent 2/3 — Analyse du marché marocain pour l'entrepreneuriat
#
# Orchestré par n8n dans le pipeline : Idéation → Marché → Hypothèses

## Structure du projet

```
agent_marche_v2/
│
├── main.py                  # Point d'entrée FastAPI
├── requirements.txt         # Dépendances Python
├── .env.example             # Template variables d'environnement
├── .env                     # Variables d'environnement (à créer, ignoré par git)
│
├── api/
│   └── router.py            # 3 endpoints : /health, /analyse, /schema
│
├── core/
│   └── config.py            # Configuration centralisée (Pydantic Settings)
│
├── models/
│   └── schemas.py           # Schémas Pydantic (AnalyseRequest, AnalyseResponse)
│
├── services/
│   └── rag_service.py       # RAG Hybride (BM25 + ChromaDB)
│
├── scripts/
│   └── index_pdfs.py        # Script d'indexation des PDFs dans ChromaDB
│
└── data/
    ├── pdfs/                # Placez vos PDFs ici
    └── chroma_db/           # Base vectorielle générée automatiquement
```

## Installation et démarrage

```bash
# 1. Créer l'environnement virtuel
python -m venv venv
venv\Scripts\activate  # Windows

# 2. Installer les dépendances
pip install -r requirements.txt

# 3. Configurer les variables d'environnement
copy .env.example .env
# Éditez .env et ajoutez votre GROQ_API_KEY

# 4. Indexer vos PDFs (placez-les dans data/pdfs/ d'abord)
python scripts/index_pdfs.py

# 5. Lancer le serveur
uvicorn main:app --host 0.0.0.0 --port 8000 --reload
```

## Endpoints

| Méthode | Endpoint  | Description                                      |
|---------|-----------|--------------------------------------------------|
| GET     | /health   | Santé du service (monitoring n8n)                |
| POST    | /analyse  | Analyse de marché principale                     |
| GET     | /schema   | Contrat JSON de sortie (documentation n8n)       |
| GET     | /docs     | Documentation Swagger UI automatique             |

## Stack Technique

- **LLM** : Groq Llama 3 70B (`llama-3.3-70b-versatile`)
- **RAG** : LangChain — EnsembleRetriever (BM25 + ChromaDB)
- **Embeddings** : `sentence-transformers/all-MiniLM-L6-v2`
- **Web Search** : `DuckDuckGoSearchRun`
- **API** : FastAPI + Uvicorn
