# Guide Intégration n8n — Agent Marché

Ce document décrit comment intégrer l'Agent Marché dans la plateforme n8n.

## Workflow n8n complet
`[Formulaire]` → `[Agent Marché]` → `[Agent Hypothèses]` → `[Agent Idéation]` → `[PDF]`

## Nœud 1 : Appel Agent Marché
- **Type** : HTTP Request
- **Method** : POST
- **URL** : `http://localhost:8000/analyse`
- **Body (JSON)** :
  ```json
  {
    "description_projet": "{{ $json.description_projet }}",
    "ville": "{{ $json.ville }}",
    "secteur": "{{ $json.secteur }}"
  }
  ```
- **Headers** : `Content-Type: application/json`
- **Output** : stocker `session_id` dans variable n8n. Les autres résultats d'analyse sont également renvoyés dans le JSON de réponse.

## Nœud 2 : Récupérer données pour Agent Hypothèses
- **Type** : HTTP Request
- **Method** : GET
- **URL** : `http://localhost:8000/sessions/{{ $json.session_id }}/hypotheses`
- **Output** : objet `pour_agent_hypotheses`

## Nœud 3 : Transmettre à Agent Hypothèses
- **Type** : HTTP Request
- **Method** : POST
- **URL** : `http://localhost:8001/hypotheses/start`  *(port Agent Hypothèses)*
- **Body** : fusionner formulaire + `pour_agent_hypotheses`

## Variables à mapper entre agents
| Variable Agent Marché | Variable Agent Hypothèses | Description |
|---|---|---|
| `score_saturation` | `contrainte_saturation` | float (0.0 à 100.0) — *Attention: normaliser de 0 à 1 si besoin de l'Agent Hypothèses* |
| `niveau_risque` | `niveau_risque_marche` | String : Faible / Modéré / Élevé |
| `nb_concurrents_directs` | `nb_concurrents` | Entier |
| `fourchette_prix_marche` | `prix_reference_marche` | Objet : {min, max, unite} |
| `part_marche_estimee_pct` | `part_marche_cible` | Pourcentage |

## Gestion d'erreurs dans n8n
- **Si HTTP 500** → nœud Error Handler → envoyer une notification email / slack.
- **Si durée > 30s** → timeout → configurer le nœud HTTP pour relancer une fois (Retry On Fail).
- Toujours vérifier que `session_id` est non null avant d'appeler le Nœud 2.
