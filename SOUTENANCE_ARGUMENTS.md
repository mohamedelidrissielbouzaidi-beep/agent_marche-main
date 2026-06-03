# Arguments Techniques — Agent Marché (PFE)

## Questions probables du jury et réponses préparées

**Q: Pourquoi RAG Hybride et pas juste un LLM ?**
**R:** Un LLM seul s'appuie sur des données pré-entraînées souvent obsolètes ou généralistes (hallucinations fréquentes). Le RAG Hybride (BM25 + Sémantique) permet de sourcer l'analyse sur de vrais rapports locaux récents (HCP, CRI, données sectorielles marocaines de notre base JSON) pour garantir des chiffres ancrés dans la réalité économique marocaine.

**Q: Pourquoi Groq et pas OpenAI ?**
**R:** L'API de Groq utilise des LPU (Language Processing Units) qui offrent une latence d'inférence exceptionnelle (< 1s pour Llama-3 70B). Pour une architecture multi-agents orchestrée via n8n où la vitesse d'exécution est critique pour l'expérience utilisateur, Groq offre le meilleur compromis coût-performance (gratuit/très peu cher) comparé à GPT-4.

**Q: Comment le système évite les hallucinations ?**
**R:** L'architecture implémente 3 garde-fous consécutifs : 
1. **Agent Critique (Self-Correction)** : un LLM secondaire à basse température (0.1) vérifie et corrige le JSON brut de l'Agent Rédacteur.
2. **Garde-fou Neuro-Symbolique** : une vérification algorithmique stricte de la densité concurrentielle croisée avec un dictionnaire déterministe de population par ville.
3. **Knowledge Base Fallback JSON** : une base d'assertions vérifiées utilisées en priorité si les sources PDF du RAG font défaut.

**Q: Comment les 3 agents communiquent-ils ?**
**R:** L'orchestration asynchrone est gérée par **n8n**. L'Agent Marché crée une analyse, stocke le résultat entier dans un dictionnaire thread-safe local (Store en mémoire via `services/session_store.py`) et renvoie un `session_id`. n8n interroge alors un endpoint spécifique (`GET /sessions/{id}/hypotheses`) pour extraire exactement les métriques utiles à l'Agent Hypothèses et lui passer ces données dans un nouveau `POST`. 

**Q: Quelle est la scalabilité du système ?**
**R:** Bien que l'actuel Agent Marché soit optimisé en local (dict + ChromaDB embarqué), l'architecture est "Ready for Scale". Le session store local peut être substitué par Redis d'une simple modification d'interface. La recherche RAG avec ChromaDB peut migrer vers un cluster ElasticSearch ou Milvus, et le Web Search DuckDuckGo vers Google Places API pour des données de concurrents en temps réel massives.

**Q: Quelle est la précision du score de saturation ?**
**R:** Il n'est pas "deviné" par le LLM, mais rectifié mathématiquement par l'étape Neuro-Symbolique. Il est calculé via une formule de densité `(nb_concurrents / (population_ville / 10 000))`. Le script croise le dictionnaire `POPULATIONS` (avec les 11 grandes villes marocaines) et le nombre de concurrents identifiés, assurant un niveau de risque toujours cohérent avec le volume d'habitants de la cible géographique.

---

## Chiffres clés à retenir
- **Latence moyenne :** < 4 secondes par analyse complète (grâce à LPU Groq).
- **Pipeline :** 5 étapes successives (`Web Search` → `RAG` → `Rédacteur (T=0.5)` → `Critique (T=0.1)` → `Neuro-Symbolique`).
- **Fallback :** 0 single point of failure (utilisation de `knowledge_base.json` si le RAG ou le Web Search échouent).
- **Endpoints n8n :** 3 principaux (`POST /analyse`, `GET /sessions/{id}/hypotheses`, `DELETE /sessions/{id}`).
- **Secteurs couverts en base experte :** 6 (Alimentaire, Restauration, Numérique, Artisanat, Transport, Éducation).
- **Villes marocaines modélisées :** 11 (Casablanca, Rabat, Tanger, Marrakech, Agadir, Fès, etc.).

---

## Schéma architecture à dessiner au tableau

Si le jury demande un dessin de l'architecture, représentez ce flux clair :

```text
       [ n8n ORCHESTRATOR ]
               │
               ▼
   [ FASTAPI AGENT MARCHÉ ]  <═══ (1) Web Search (DuckDuckGo)
     │         │
     │         ├── (2) RAG (ChromaDB + BM25) / ou Base JSON statique
     │         │
     │         ├── (3) Agent Rédacteur (Groq Llama-3 70B, T=0.5)
     │         │
     │         ├── (4) Agent Critique (Self-Correction LLM, T=0.1)
     │         │
     │         └── (5) Moteur Neuro-Symbolique (Python Guardrails)
     ▼
[ SESSION STORE ] ───>  (6) Endpoint GET /sessions/{id}/hypotheses
    (Mémoire)                      │
                                   ▼
                         [ AGENT HYPOTHÈSES ]
```

**Explication en dessinant :**
1. L'Agent Marché reçoit la requête de n8n.
2. Il enrichit le contexte (Web + RAG).
3. Le Rédacteur synthétise.
4. Le Critique valide les contraintes métier (prix MAD, cohérence marocaine).
5. Le moteur Neuro-Symbolique corrige le score de saturation mathématiquement.
6. Le tout est stocké et renvoyé à l'orchestrateur.
