"""
scripts/demo_jury.py — Script de démonstration autonome pour soutenance PFE
===========================================================================
Simule 3 analyses en séquence via l'API de l'Agent Marché et affiche
un rapport stylisé dans le terminal.
Prérequis : le serveur uvicorn doit tourner sur localhost:8000.
"""

import time
import requests
import json
import sys

BASE_URL = "http://localhost:8000"

CAS_TEST = [
    {
        "titre": "CAS 1 — Épicerie de quartier",
        "payload": {
            "projet": "Épicerie de quartier bio",
            "ville": "Tanger",
            "secteur": "commerce_alimentaire"
        }
    },
    {
        "titre": "CAS 2 — Agence digitale",
        "payload": {
            "projet": "Agence de marketing digital et réseaux sociaux",
            "ville": "Casablanca",
            "secteur": "services_numeriques"
        }
    },
    {
        "titre": "CAS 3 — Restaurant traditionnel",
        "payload": {
            "projet": "Restaurant de cuisine marocaine traditionnelle",
            "ville": "Marrakech",
            "secteur": "restauration"
        }
    }
]

def check_server():
    try:
        requests.get(f"{BASE_URL}/health", timeout=3)
        return True
    except requests.exceptions.ConnectionError:
        return False

def print_separator(char="═", length=40):
    print(char * length)

def run_demo():
    print_separator("═", 50)
    print("🚀 DÉMARRAGE DE LA DÉMO — AGENT MARCHÉ (PFE)")
    print_separator("═", 50)
    print()

    if not check_server():
        print("❌ ERREUR : Le serveur n'est pas accessible sur http://localhost:8000")
        print("   Veuillez lancer : uvicorn main:app --port 8000")
        sys.exit(1)

    resultats = []
    score = 0

    for idx, cas in enumerate(CAS_TEST, 1):
        titre = cas["titre"]
        payload = cas["payload"]
        
        # Mapping de l'ancien format n8n vers AnalyseRequest (description_projet -> projet)
        if "description_projet" in payload and "projet" not in payload:
            payload["projet"] = payload.pop("description_projet")

        print_separator("═", 40)
        print(f"🏪 {titre}")
        print_separator("═", 40)
        
        start_time = time.time()
        
        try:
            # 1. Appel principal
            res = requests.post(f"{BASE_URL}/analyse", json=payload, timeout=60)
            duree = round(time.time() - start_time, 1)
            
            if res.status_code == 200:
                data = res.json()
                session_id = data.get("session_id", "inconnu")
                analyse = data.get("analyse_marche", {})
                concurrents = data.get("concurrents", [])
                opportunites = data.get("opportunites", [])
                menaces = data.get("menaces", [])
                dph = data.get("donnees_pour_hypotheses", {})
                fp = dph.get("fourchette_prix_marche", {})
                
                score_sat = analyse.get("score_saturation", 0)
                niveau = analyse.get("niveau_risque", "Inconnu")
                
                # 2. Appel pour l'Agent Hypothèses (vérification)
                res_hypo = requests.get(f"{BASE_URL}/sessions/{session_id}/hypotheses", timeout=5)
                hypo_ok = res_hypo.status_code == 200
                
                print(f"⏱  Durée analyse  : {duree}s")
                print(f"🆔 Session ID     : {session_id[:8]}...")
                print(f"📊 Saturation     : {score_sat} → Risque {niveau.upper()}")
                print(f"👥 Concurrents    : {len(concurrents)} directs identifiés")
                for c in concurrents[:3]:
                    print(f"   • {c.get('nom')} ({c.get('type')})")
                if len(concurrents) > 3:
                    print("   • ...")
                
                print(f"💡 Opportunités   : {len(opportunites)} identifiées")
                for o in opportunites[:2]:
                    print(f"   • {o}")
                
                print(f"⚠️  Menaces        : {len(menaces)} identifiées")
                for m in menaces[:2]:
                    print(f"   • {m}")
                
                print(f"💰 Prix marché    : {fp.get('min')} - {fp.get('max')} {fp.get('unite')}")
                print(f"📈 Tendance       : {analyse.get('tendance', 'Stable')}")
                
                if hypo_ok:
                    hypo_data = res_hypo.json().get("pour_agent_hypotheses", {})
                    print("✅ Données → Agent Hypothèses : PRÊTES")
                    print(f"   score_saturation: {hypo_data.get('score_saturation')}")
                    print(f"   nb_concurrents_directs: {hypo_data.get('nb_concurrents_directs')}")
                    print(f"   part_marche_estimee_pct: {hypo_data.get('part_marche_estimee_pct')}")
                else:
                    print("❌ Données → Agent Hypothèses : ÉCHEC")
                
                print_separator("═", 40)
                print()
                
                resultats.append({
                    "projet": payload["projet"].split()[0] + " " + payload["ville"],
                    "duree": f"{duree}s",
                    "risque": niveau.upper(),
                    "statut": "✅ OK" if hypo_ok else "⚠️ ERR"
                })
                score += 1 if hypo_ok else 0
                
            else:
                print(f"❌ Erreur API ({res.status_code}) : {res.text}")
                resultats.append({
                    "projet": payload["projet"].split()[0] + " " + payload["ville"],
                    "duree": f"{duree}s",
                    "risque": "ERREUR",
                    "statut": "❌ FAIL"
                })
                
        except Exception as e:
            print(f"❌ Exception : {e}")
            resultats.append({
                "projet": payload["projet"].split()[0] + " " + payload["ville"],
                "duree": "N/A",
                "risque": "TIMEOUT/ERR",
                "statut": "❌ FAIL"
            })

    # Tableau récapitulatif
    print("╔════════════════════════════╦════════╦═══════════╦══════════╗")
    print("║ Projet                     ║ Durée  ║ Risque    ║ Statut   ║")
    print("╠════════════════════════════╬════════╬═══════════╬══════════╣")
    
    for r in resultats:
        projet = r["projet"].ljust(26)[:26]
        duree = r["duree"].ljust(6)
        risque = r["risque"].ljust(9)
        statut = r["statut"].ljust(8)
        print(f"║ {projet} ║ {duree} ║ {risque} ║ {statut} ║")
        
    print("╚════════════════════════════╩════════╩═══════════╩══════════╝")
    
    if score == len(CAS_TEST):
        print(f"Score global : {score}/{len(CAS_TEST)} ✅ — Agent Marché PRÊT POUR SOUTENANCE")
    else:
        print(f"Score global : {score}/{len(CAS_TEST)} ⚠️ — Problèmes détectés")

if __name__ == "__main__":
    run_demo()
