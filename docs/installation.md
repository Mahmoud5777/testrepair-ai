# Installation et démonstration

Configuration vérifiée sous Windows avec Python 3.13.2, pytest 9.1.1 et Git 2.47.0. Depuis la racine du dépôt, suivre le [README Windows](../README.md) ou utiliser les chemins ci-dessous sur Linux et macOS.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.lock
.venv/bin/python -m pip install --no-build-isolation --no-deps -e .
.venv/bin/python -m pytest -q
.venv/bin/testrepair verify
.venv/bin/testrepair run-all --variant P1 --results results/demo/P1
.venv/bin/testrepair run-all --variant P2 --results results/demo/P2
.venv/bin/testrepair report --results results/demo --labels evaluation/labels.json --output reports/demo
```

Les sous-commandes sont aussi accessibles via `python -m testrepair.cli` avec le Python de l’environnement virtuel. Utiliser un dossier `--results` neuf pour compter une seule campagne.

## Installer comme outil

Pour une installation dans un environnement virtuel sans lien éditable avec le dépôt, lancer `python -m pip install .` depuis la racine avec cet environnement activé. Le paquet contient la commande et les deux prompts. Les scénarios et les références restent dans le dépôt de données. Depuis un autre répertoire, passer leurs chemins explicitement. Exemple PowerShell avec l’environnement virtuel activé.

~~~powershell
$depot = "C:/chemin/vers/testrepair-ai"
testrepair verify --scenarios "$depot/scenarios"
testrepair run S01 --scenarios "$depot/scenarios" --results results/essai
testrepair report --results results/essai --labels "$depot/evaluation/labels.json" --output reports/essai
~~~

## Lire le résultat

Dans le dossier de chaque exécution, `result.json` reprend le résultat de la dernière tentative, `environment.json` contient les versions, les réglages et les empreintes des entrées, et `code.diff` contient le diff des sources. Chaque dossier `attempt-N/` conserve son propre résultat, ses sorties pytest, le journal `analysis.json` si l’analyse a été appelée et le diff proposé si disponible.

`before_summary` décrit les anciens tests sur le code cible avant application. Utiliser `verify` pour les exercer sur le code initial. `summary` compte les statuts techniques des exécutions présentes dans le dossier indiqué.

## Dépannage

- Si l’exécutable est introuvable, réinstaller le projet avec le Python de l’environnement virtuel.
- Si `verify` échoue, vérifier le manifeste, les deux instantanés et les tests du scénario.
- Pour `patch_rejected`, consulter le message dans `result.json` et la proposition dans `attempt-N/proposal.diff`.
- Pour `provider_error` en mode réel, vérifier l’installation et la configuration de `testrepair.ai.service.analyze`. [Contrat d’intégration](../contracts/README.md)

## Fournisseur Chat Completions

| Variable | Rôle |
|---|---|
| `TESTREPAIR_API_KEY` | Autorisation explicite pour le point d’accès configuré |
| `GROQ_API_KEY` ou `OPENAI_API_KEY` | Autorisation pour leur hôte officiel respectif si la variable explicite est absente |
| `TESTREPAIR_BASE_URL` | URL de base compatible, par défaut `https://api.openai.com/v1` |
| `TESTREPAIR_MODEL` | Modèle choisi, par défaut `gpt-4o-mini` pour la CLI |
| `TESTREPAIR_RESPONSE_FORMAT` | Choix `auto`, `json_schema`, `json_object` ou `none` |
| `TESTREPAIR_MAX_COMPLETION_TOKENS` | Plafond sur `api.groq.com`, entier décimal strictement positif, par défaut `4096` |
| `TESTREPAIR_REASONING_EFFORT` | Effort pour `openai/gpt-oss-20b` sur `api.groq.com`, valeurs `low`, `medium` ou `high`, par défaut `low` |

`auto` demande un schéma strict pour les deux modèles GPT-OSS Groq configurés et un objet JSON pour les autres modèles. Un HTTP 400 explicitement lié au format ou à la génération JSON autorise un repli vers l’objet JSON, puis éventuellement l’omission du format. Les réponses tronquées, filtrées ou invalides sont enregistrées avec le statut `invalid_response`. Pour les erreurs HTTP, `analysis.provider_metadata` conserve le statut et, selon la disponibilité, le code, l’identifiant de requête et le texte d’échec expurgé.

Une erreur 429 ou 5xx transitoire peut être relancée une seule fois si `Retry-After` entre dans le délai restant et la limite d’attente de 15 secondes. Le client accepte les secondes et les dates HTTP. Les erreurs d’accès et les quotas épuisés arrêtent la tentative. [Campagne Groq](../01-campagne-ia/README.md)
