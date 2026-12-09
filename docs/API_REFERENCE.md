# API locale TestRepair

L’API FastAPI écoute par défaut sur `http://127.0.0.1:8000`. Swagger est disponible sur `/docs` et le contrat OpenAPI sur `/openapi.json`. Les échanges utilisent JSON, sauf les téléchargements. Démarrer le serveur depuis le même venv que la CLI. [Installation](INSTALLATION.md)

## Projets et analyses

- `POST /api/projects/detect` lit les marqueurs d’un chemin et renvoie le projet ainsi que son état Git. Les champs sont `path`, `build_tool`, `base` et `head`. Seul `path` est requis.
- `GET /api/projects` liste les projets enregistrés. `GET /api/projects/{id}` ajoute la dernière analyse et la référence associée.
- `POST /api/analyses` crée une analyse et retourne `202 Accepted`, un identifiant et l’en-tête `Location` du statut. Envoyer `path` et `trust_project: true`. Le mode par défaut est `deterministic`. Les options comprennent `test_path` pour pytest, `java_test`, `java_module`, `integration_tests`, `requirements_file`, `timeout`, `keep_workspace`, `propose_patch`, `backend`, `base`, `head` et `base_analysis_id`.
- `GET /api/analyses` accepte `q`, `project_id`, `language`, `category`, `status`, `execution_status`, `since` et `until`. Les dates inclusives s’expriment en `AAAA-MM-JJ` en UTC. Les listes acceptent `limit` de 1 à 100 et `offset` et renvoient `items`, `total`, `limit`, `offset`.
- `GET /api/analyses/{id}` renvoie les exécutions, les cas individuels et les résumés persistés. `GET /api/analyses/{id}/status` permet de suivre `activity` à un coût moindre. Les activités `queued`, `running` et `cancelling` précèdent un état final. `interrupted` indique une activité active au moment d’un arrêt inattendu.
- `POST /api/analyses/{id}/cancel` demande l’arrêt d’une analyse ou d’une validation annulable. `DELETE /api/analyses/{id}` supprime une analyse inactive et ses artefacts enregistrés. La copie de réparation conservée est gérée séparément.

Les références Git sélectionnent les commits du diff. L’API exécute les fichiers actuels dans une copie. `base_analysis_id` sélectionne les résultats déjà enregistrés d’une analyse externe du même projet.

## Diagnostic, correctifs et rapports

- `GET /api/analyses/{id}/diagnosis` sélectionne le dernier diagnostic préférant l’exécution de tête. `execution_id` permet d’en sélectionner une autre.
- `GET /api/analyses/{id}/patch` renvoie la proposition sélectionnée et ses validations. Sans proposition, le champ `patch` vaut `null`. Le paramètre `patch_id` sélectionne une proposition antérieure.
- `POST /api/analyses/{id}/patch/generate` lance une proposition à partir du diagnostic. Le corps est `{}` ou contient `diagnosis_id`.
- `POST /api/analyses/{id}/patch/approve` et `POST /api/analyses/{id}/patch/reject` exigent `patch_id` et `confirm: true`. `note` est facultatif. Les étapes suivantes sont `POST /api/analyses/{id}/patch/apply` avec `patch_id`, puis `POST /api/analyses/{id}/patch/validate` avec `patch_id` et `trust_project: true`.
- `GET /api/analyses/{id}/patch/export?patch_id=<id>` télécharge le diff vérifié. `GET /api/analyses/{id}/report` renvoie le rapport. Utiliser `format=markdown` pour Markdown et `download=true` pour un fichier.
- `GET /api/analyses/{id}/artifacts` liste les fichiers. `GET /api/analyses/{id}/artifacts/{artifact_id}` contrôle l’appartenance, la taille et l’empreinte avant téléchargement. La limite de lecture est de 32 Mio par artefact.

## Statistiques et réglages

- `GET /api/dashboard/summary` interroge le stockage. `statuses.completed` dénombre les analyses terminées, y compris celles qui ont identifié des tests rouges. `repair_success_rate` divise les propositions ayant au moins une validation réussie par toutes les propositions enregistrées. Sa valeur est nulle sans proposition. La durée moyenne repose sur les exécutions de tête.
- `GET /api/settings/llm` renvoie l’état de Groq, la présence des clés, les réglages effectifs et l’état Docker. La réponse conserve la structure des anciens réglages. Les anciens fournisseurs portent `enabled: false`. `PUT /api/settings/llm` accepte `order`, `providers` et `runtime`. Une entrée fournisseur accepte `name`, `model`, `key`, `clear_key` et `free_tier_confirmed`. Les champs omis laissent la valeur locale en place.
- `POST /api/settings/llm/test` exige `provider: "groq"` et `confirm: true`. La sonde envoie un message de contrôle générique et renvoie un statut et un motif prédéfini. L’API rejette les autres fournisseurs avec `422`. Elle lit les réglages au démarrage et lors des GET sans contacter Groq.
- `GET /healthz` indique que le stockage est ouvert et que le serveur répond.

Une ressource absente renvoie `404`. Un état incompatible, une activité déjà en cours ou un artefact devenu indisponible renvoie `409`. Les entrées invalides renvoient `422`, une file saturée `503`, et une origine de navigateur refusée `403`. Une erreur JSON contient `code` et `message`, parfois `fields`. Les champs de validation contiennent des noms et des types d’erreur.

## Exemple PowerShell

~~~powershell
$api = 'http://127.0.0.1:8000'
$body = @{path = 'C:/Projects/Projet confiance'; trust_project = $true} | ConvertTo-Json
$job = Invoke-RestMethod "$api/api/analyses" -Method Post -ContentType 'application/json' -Body $body
Invoke-RestMethod "$api/api/analyses/$($job.id)/status"
~~~

Le serveur accepte les hôtes loopback. Le proxy Vite conserve l’hôte du navigateur. Par défaut les origines de développement `localhost:5173` et `127.0.0.1:5173` sont autorisées en HTTP. Pour un client séparé autorisé, configurer `TESTREPAIR_API_ORIGINS` avec des origines précises séparées par des virgules. [Sécurité](SECURITY.md)
