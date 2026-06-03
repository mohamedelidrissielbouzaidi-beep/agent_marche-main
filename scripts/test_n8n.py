"""
scripts/test_n8n.py — Simulation complète du workflow n8n
==========================================================
Simule exactement ce que n8n va faire en production :
  1. POST /analyse    → Lance le pipeline complet
  2. GET  /sessions/{id}/hypotheses → Vérifie les données pour l'Agent Hypothèses
  3. GET  /sessions/{id}            → Vérifie le résultat complet
  4. DELETE /sessions/{id}          → Nettoie la session
  5. GET  /health                   → Vérifie l'état de l'agent

Usage :
  # (Le serveur doit tourner sur localhost:8000)
  python scripts/test_n8n.py

Dépendances : uniquement requests + json (stdlib)
"""

import json
import sys
import time
import requests

# ─────────────────────────────────────────────────────────────────────────────
# Configuration
# ─────────────────────────────────────────────────────────────────────────────

BASE_URL = "http://localhost:8000"
TIMEOUT  = 180   # secondes — le pipeline LLM peut prendre du temps

# Payload de test — simule une requête venant de n8n / Agent Idéation
PAYLOAD_TEST = {
    "session_id": "",          # Vide → l'agent génère un UUID automatiquement
    "projet":   "Épicerie de quartier spécialisée en produits bio et locaux",
    "ville":    "Tanger",
    "secteur":  "Commerce alimentaire",
}

# ─────────────────────────────────────────────────────────────────────────────
# Helpers d'affichage
# ─────────────────────────────────────────────────────────────────────────────

def _sep(char="─", width=60):
    print(char * width)

def _titre(texte: str):
    _sep("═")
    print(f"  {texte}")
    _sep("═")

def _section(texte: str):
    _sep()
    print(f"  {texte}")
    _sep()

def _ok(msg: str):
    print(f"  ✅  {msg}")

def _err(msg: str):
    print(f"  ❌  {msg}")

def _info(msg: str):
    print(f"  ℹ️   {msg}")

def _warn(msg: str):
    print(f"  ⚠️   {msg}")

def _json_pretty(data: dict, max_chars: int = 400):
    """Affiche un extrait lisible du JSON."""
    text = json.dumps(data, ensure_ascii=False, indent=2)
    if len(text) > max_chars:
        text = text[:max_chars] + "\n  ... (tronqué)"
    for line in text.split("\n"):
        print(f"    {line}")


# ─────────────────────────────────────────────────────────────────────────────
# Étapes de test
# ─────────────────────────────────────────────────────────────────────────────

results: dict = {
    "health":      False,
    "analyse":     False,
    "hypotheses":  False,
    "session_get": False,
    "delete":      False,
}
session_id: str = ""


def test_health():
    """Étape 0 — Vérifier que le serveur est en ligne."""
    _section("ETAPE 0 : GET /health")
    try:
        r = requests.get(f"{BASE_URL}/health", timeout=10)
        if r.status_code == 200:
            data = r.json()
            _ok(f"Serveur en ligne | Agent: {data.get('agent')} | LLM: {data.get('llm')}")
            _ok(f"ChromaDB: {data.get('rag', {}).get('chroma_db')} | "
                f"Chunks: {data.get('rag', {}).get('chunks_indexes')}")
            _ok(f"Header X-Agent: {r.headers.get('X-Agent', 'absent')}")
            results["health"] = True
        else:
            _err(f"Status inattendu : {r.status_code}")
    except requests.ConnectionError:
        _err(
            f"Connexion refusee sur {BASE_URL}.\n"
            f"  Lancez le serveur : uvicorn main:app --port 8000 --reload"
        )
        sys.exit(1)


def test_analyse():
    """Étape 1 — POST /analyse (pipeline complet)."""
    global session_id

    _section(f"ETAPE 1 : POST /analyse")
    _info(f"Payload : {json.dumps(PAYLOAD_TEST, ensure_ascii=False)}")
    _warn("Le pipeline LLM peut prendre 30-90 secondes...")

    t0 = time.time()
    try:
        r = requests.post(
            f"{BASE_URL}/analyse",
            json=PAYLOAD_TEST,
            timeout=TIMEOUT,
        )
        duree = round(time.time() - t0, 1)

        if r.status_code == 200:
            data = r.json()
            session_id = data.get("session_id", "")
            analyse    = data.get("analyse_marche", {})
            nb_conc    = len(data.get("concurrents", []))

            _ok(f"Analyse reussie en {duree}s")
            _ok(f"session_id        : {session_id}")
            _ok(f"score_saturation  : {analyse.get('score_saturation')}")
            _ok(f"niveau_risque     : {analyse.get('niveau_risque')}")
            _ok(f"tendance          : {analyse.get('tendance')}")
            _ok(f"concurrents       : {nb_conc} identifies")
            _ok(f"Header X-Agent    : {r.headers.get('X-Agent', 'absent')}")

            results["analyse"] = bool(session_id)

        else:
            duree_str = f"{duree}s"
            _err(f"Status {r.status_code} apres {duree_str}")
            _json_pretty(r.json())

    except requests.Timeout:
        _err(f"Timeout apres {TIMEOUT}s — le pipeline est trop lent.")
    except Exception as exc:
        _err(f"Erreur inattendue : {exc}")


def test_hypotheses():
    """Étape 2 — GET /sessions/{id}/hypotheses (données pour Agent Hypothèses)."""
    _section(f"ETAPE 2 : GET /sessions/{session_id}/hypotheses")

    if not session_id:
        _warn("Pas de session_id — etape ignoree.")
        return

    try:
        r = requests.get(
            f"{BASE_URL}/sessions/{session_id}/hypotheses",
            timeout=15,
        )
        if r.status_code == 200:
            data = r.json()
            ph   = data.get("pour_agent_hypotheses", {})
            fp   = ph.get("fourchette_prix_marche", {})

            _ok("Donnees pour Agent Hypotheses presentes")
            _ok(f"score_saturation       : {ph.get('score_saturation')}")
            _ok(f"niveau_risque          : {ph.get('niveau_risque')}")
            _ok(f"nb_concurrents_directs : {ph.get('nb_concurrents_directs')}")
            _ok(f"fourchette_prix_marche : {fp.get('min')}–{fp.get('max')} {fp.get('unite')}")
            _ok(f"part_marche_estimee    : {ph.get('part_marche_estimee_pct')}%")

            # Vérifications de structure
            champs_requis = [
                "score_saturation", "niveau_risque", "nb_concurrents_directs",
                "fourchette_prix_marche", "part_marche_estimee_pct",
                "tendance", "ville", "secteur",
            ]
            manquants = [c for c in champs_requis if c not in ph]
            if manquants:
                _warn(f"Champs manquants dans pour_agent_hypotheses : {manquants}")
            else:
                _ok("Tous les champs requis par l'Agent Hypotheses sont presents")

            results["hypotheses"] = not manquants

        else:
            _err(f"Status {r.status_code}")
            _json_pretty(r.json())

    except Exception as exc:
        _err(f"Erreur : {exc}")


def test_get_session():
    """Étape 3 — GET /sessions/{id} (résultat complet)."""
    _section(f"ETAPE 3 : GET /sessions/{session_id}")

    if not session_id:
        _warn("Pas de session_id — etape ignoree.")
        return

    try:
        r = requests.get(f"{BASE_URL}/sessions/{session_id}", timeout=15)
        if r.status_code == 200:
            data     = r.json()
            nb_keys  = len(data.keys())
            nb_conc  = len(data.get("concurrents", []))
            nb_opps  = len(data.get("opportunites", []))
            nb_men   = len(data.get("menaces", []))

            _ok(f"Session recuperee — {nb_keys} champs")
            _ok(f"Concurrents  : {nb_conc}")
            _ok(f"Opportunites : {nb_opps}")
            _ok(f"Menaces      : {nb_men}")
            _ok(f"Timestamp    : {data.get('timestamp')}")
            results["session_get"] = True

        else:
            _err(f"Status {r.status_code}")
            _json_pretty(r.json())

    except Exception as exc:
        _err(f"Erreur : {exc}")


def test_delete():
    """Étape 4 — DELETE /sessions/{id} (nettoyage)."""
    _section(f"ETAPE 4 : DELETE /sessions/{session_id}")

    if not session_id:
        _warn("Pas de session_id — etape ignoree.")
        return

    try:
        r = requests.delete(f"{BASE_URL}/sessions/{session_id}", timeout=10)
        if r.status_code == 200:
            data = r.json()
            _ok(f"Session supprimee : {data.get('deleted')}")
            _ok(f"session_id confirme : {data.get('session_id')}")
            results["delete"] = True

        else:
            _err(f"Status {r.status_code}")
            _json_pretty(r.json())

        # Vérification : la session ne doit plus exister
        r2 = requests.get(f"{BASE_URL}/sessions/{session_id}", timeout=10)
        if r2.status_code == 404:
            _ok("Verification post-delete : 404 confirme (session bien supprimee)")
        else:
            _warn(f"Verification post-delete : status {r2.status_code} inattendu")

    except Exception as exc:
        _err(f"Erreur : {exc}")


# ─────────────────────────────────────────────────────────────────────────────
# Rapport final
# ─────────────────────────────────────────────────────────────────────────────

def rapport_final():
    """Affiche le rapport de test synthétique."""
    _titre("RAPPORT DE TEST N8N — AGENT MARCHE v2.0")

    lignes = [
        ("Health Check",             results["health"]),
        ("POST /analyse (pipeline)", results["analyse"]),
        ("GET  /hypotheses",         results["hypotheses"]),
        ("GET  /sessions/{id}",      results["session_get"]),
        ("DELETE /sessions/{id}",    results["delete"]),
    ]

    nb_ok  = sum(1 for _, ok in lignes if ok)
    nb_tot = len(lignes)

    for nom, ok in lignes:
        status = "✅ PASS" if ok else "❌ FAIL"
        print(f"  {status}  {nom}")

    _sep()
    note = f"{nb_ok}/{nb_tot}"
    if nb_ok == nb_tot:
        print(f"  RESULTAT : {note} — Tous les tests passes ! Agent pret pour n8n.")
    else:
        print(f"  RESULTAT : {note} — Des tests ont echoue. Verifiez les logs ci-dessus.")
    _sep("═")

    return nb_ok == nb_tot


# ─────────────────────────────────────────────────────────────────────────────
# Main
# ─────────────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    _titre("SIMULATION WORKFLOW N8N — AGENT MARCHE v2.0")
    _info(f"Serveur cible : {BASE_URL}")
    _info(f"Payload       : {PAYLOAD_TEST['projet']} / {PAYLOAD_TEST['ville']}")
    print()

    test_health()
    test_analyse()
    test_hypotheses()
    test_get_session()
    test_delete()

    print()
    success = rapport_final()

    sys.exit(0 if success else 1)
