# Installation et démonstration

TestRepair AI requiert Python 3.11 ou supérieur. `requirements.lock` fixe les versions de pytest, SQLAlchemy, Alembic, Pydantic, packaging, setuptools et de leurs dépendances. Git fournit l’historique et l’état du dépôt. Les projets Python sans Git restent exécutables.

## Installer depuis les sources

Exécutez les commandes depuis la racine de TestRepair AI. Le parcours Windows a été vérifié avec Python 3.13.2 et pytest 9.1.1 dans un venv neuf. [Résultats de validation](MILESTONE_13_VALIDATION_REPORT.md)

### Windows PowerShell

```powershell
python -m venv .venv
$python = '.\.venv\Scripts\python.exe'
& $python -m pip install -r requirements.lock
& $python -m pip install --no-build-isolation --no-deps -e .
& $python -m pip check
.\.venv\Scripts\testrepair.exe doctor
```

### Linux et macOS

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.lock
.venv/bin/python -m pip install --no-build-isolation --no-deps -e .
.venv/bin/python -m pip check
.venv/bin/testrepair doctor
```

Pour une installation hors ligne, préparez un dossier de roues compatible avec votre Python et votre système. Sur une machine connectée, exécutez `python -m pip download --only-binary=:all: --dest <wheelhouse> -r requirements.lock`. Ajoutez ensuite `--no-index --find-links <wheelhouse>` à l’installation du lock et `--no-index` à l’installation éditable. Utilisez le même environnement pour `pip check` et `doctor`.

`python -m testrepair.cli` donne accès aux mêmes commandes avec le Python du venv. Pour appeler `testrepair` sans chemin, activez le venv ou ajoutez son répertoire d’exécutables à votre chemin de recherche. [Dépannage](TROUBLESHOOTING.md)

## Démarrer FastAPI et React

Installer Node.js 24 et npm pour développer ou construire le dashboard. Avec le venv et depuis la racine, lancer l’API.

~~~powershell
.\.venv\Scripts\python.exe -m testrepair.api
~~~

Sous Linux et macOS, utiliser `.venv/bin/python -m testrepair.api`. Le serveur applique les migrations et écoute sur `127.0.0.1:8000`. `--storage-dir <dossier>` sélectionne un stockage. Lancer le frontend dans un second terminal ouvert à la racine.

~~~powershell
Set-Location frontend
npm.cmd ci
npm.cmd run dev
~~~

Sur POSIX, utiliser `cd frontend`, `npm ci` et `npm run dev`. Ouvrir `http://127.0.0.1:5173`. Le proxy Vite relaie les routes API vers le port 8000. Si le port de l’API change, définir `TESTREPAIR_API_URL` dans le terminal de Vite. Lancer `npm run build` pour produire les fichiers statiques et `npm run preview` pour prévisualiser ce build localement. Utiliser le même `TESTREPAIR_STORAGE_DIR` pour la CLI et l’API si le stockage diffère de la valeur par défaut. Garder ce dossier hors des projets analysés et de leur dépôt Git. [API](API_REFERENCE.md) · [Stockage](DATA_STORAGE.md) · [Démonstration](USER_GUIDE.md#démonstration-du-tableau-de-bord) · [Docker](DOCKER.md)

Git est utile pour les diffs et les références. Pour Java, installer le JDK correspondant au projet ainsi que Maven ou Gradle si un wrapper adéquat est absent. Java nécessite des dépendances de build déjà présentes dans les caches. [Adaptateur Java](JAVA_ADAPTER.md)

## Préparer un projet Python externe

TestRepair utilise l’interpréteur désigné par `--python`, un environnement virtuel détecté ou un interpréteur système compatible. Cet environnement doit déjà disposer de pytest et des dépendances du projet. Installez celles-ci selon les instructions du projet après les avoir examinées. `analyze` exécute le projet dans une copie avec les permissions du compte courant. [Guide utilisateur](USER_GUIDE.md) · [Sécurité](SECURITY.md)

Le diagnostic local et la démonstration fonctionnent sans clé API. Pour activer le diagnostic assisté, configurer une clé Groq Free dans **Paramètres** ou dans l’environnement de l’API ou de la CLI. Docker est facultatif. [Configuration Groq](LLM_PROVIDERS.md)

## Installer comme outil

Pour une installation dans un environnement virtuel sans lien éditable avec le dépôt, lancer `python -m pip install .` depuis la racine avec cet environnement activé. Le paquet contient la commande, les prompts, les schémas et les migrations. Les scénarios et les références restent dans le dépôt de données. Depuis un autre répertoire, passer leurs chemins explicitement. Exemple PowerShell avec l’environnement virtuel activé.

~~~powershell
$depot = "C:/chemin/vers/testrepair-ai"
testrepair verify --scenarios "$depot/scenarios"
testrepair run S01 --scenarios "$depot/scenarios" --results results/essai
testrepair report --results results/essai --labels "$depot/evaluation/labels.json" --output reports/essai
~~~

## Lire le résultat

Pour un projet externe, `history` liste les analyses sauvegardées et `report <id>` rassemble les données persistées. Pour un benchmark, `result.json` reprend le résultat de la dernière tentative, `environment.json` contient les versions, les réglages et les empreintes des entrées, et `code.diff` contient le diff des sources. Chaque dossier `attempt-N/` conserve son propre résultat, ses sorties pytest, le journal `analysis.json` si l’analyse a été appelée et le diff proposé si disponible. Utilisez un dossier `--results` neuf pour compter une seule campagne. [Référence CLI](CLI_REFERENCE.md)

`before_summary` décrit les anciens tests sur le code cible avant application. Utiliser `verify` pour les exercer sur le code initial. `summary` compte les statuts techniques des exécutions présentes dans le dossier indiqué.

## Dépannage

- Si l’exécutable est introuvable, réinstaller le projet avec le Python de l’environnement virtuel.
- Si `verify` échoue, vérifier le manifeste, les deux instantanés et les tests du scénario.
- Pour `patch_rejected`, consulter le message dans `result.json` et la proposition dans `attempt-N/proposal.diff`.
- Pour `provider_error` dans un benchmark, vérifier la clé Groq et la confirmation de l’offre gratuite. [Fournisseurs IA](LLM_PROVIDERS.md)

## Fournisseur du benchmark

`run --backend ai` utilise le client Groq historique. Configurer Groq Free avec `GROQ_API_KEY` et `TESTREPAIR_GROQ_FREE_TIER_CONFIRMED=true`. Les variables historiques `TESTREPAIR_API_KEY` et `TESTREPAIR_MODEL` sont aussi lues pour Groq. Si `TESTREPAIR_BASE_URL` est défini, il doit désigner `https://api.groq.com/openai/v1`. [Configuration gratuite](LLM_PROVIDERS.md)

- `TESTREPAIR_RESPONSE_FORMAT` accepte `auto`, `json_schema`, `json_object` ou `none`.
- `TESTREPAIR_MAX_COMPLETION_TOKENS` fixe un plafond strictement positif, de `4096` par défaut.
- `TESTREPAIR_REASONING_EFFORT` s’applique à `openai/gpt-oss-20b` et accepte `low`, `medium` ou `high`. Le réglage par défaut est `low`.

`auto` demande un schéma strict pour les deux modèles GPT-OSS Groq configurés et un objet JSON pour les autres modèles. Un HTTP 400 explicitement lié au format ou à la génération JSON autorise un repli vers l’objet JSON, puis éventuellement l’omission du format. Les réponses tronquées, filtrées ou invalides sont enregistrées avec le statut `invalid_response`. Pour les erreurs HTTP, `analysis.provider_metadata` conserve le statut et, selon la disponibilité, le code, l’identifiant de requête et le texte d’échec expurgé.

Une erreur 429 ou 5xx transitoire peut être relancée une seule fois si `Retry-After` entre dans le délai restant et la limite d’attente de 15 secondes. Le client accepte les secondes et les dates HTTP. Les erreurs d’accès et les quotas épuisés arrêtent la tentative. [Campagne Groq](../01-campagne-ia/README.md)
