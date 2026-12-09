# Exécuter pytest sur un projet Python externe

`run-project` utilise par défaut le répertoire réel du projet Python comme répertoire de travail. Avec `--workspace copy`, il sonde l’interpréteur et lance la collecte puis les tests depuis une copie. Les plugins, fixtures et imports s’exécutent dès la collecte avec les droits et l’accès réseau du compte courant. Utiliser cette commande pour les projets dont on accepte d’exécuter le code. [Workspace contrôlé](CONTROLLED_WORKSPACE.md)

## Lancement et sélection de l’interpréteur

```powershell
$project = 'C:\Projects\my-python-app'
$storage = "$env:LOCALAPPDATA\TestRepairAI"
$results = Join-Path $storage 'results'
testrepair run-project $project --workspace copy --test-path 'tests' --pytest-timeout 120 --persist --storage-dir $storage --results $results
```

- `--python` désigne le fichier exécutable de Python. En son absence, le runner privilégie `.venv`, puis `venv`, `env` et les autres environnements virtuels locaux détectés. Un environnement local inutilisable ou dépourvu de pytest produit une erreur explicite.
- Pour un projet sans environnement virtuel, le runner cherche un Python système compatible hors du projet et des environnements virtuels. Il utilise la contrainte Python déclarée et, pour ce choix système, la version indiquée par `.python-version` lorsqu’elle est détectée. Le runner accepte les interpréteurs Python 3.8 ou ultérieurs. Les tests utilisent le pytest et les dépendances déjà présents dans l’environnement choisi.
- `--test-path` sélectionne un dossier, un fichier ou un identifiant pytest tel que `tests/test_api.py::test_get` à l’intérieur du projet. Par défaut, pytest applique la sélection de la configuration du projet.
- `--pytest-timeout` fixe un budget partagé entre la collecte et l’exécution, de 60 secondes par défaut. La vérification de l’interpréteur a son propre délai. Le JSON indique la durée totale et les durées par étape.
- `--results` choisit le répertoire d’export. Par défaut, les exports se trouvent dans `results` sous le répertoire de stockage. `--storage-dir` remplace `TESTREPAIR_STORAGE_DIR` ou `~/.testrepair-ai`. Ces dossiers d’écriture doivent se trouver hors du projet et de son dépôt Git.

## Résultats et historique

La sortie JSON indique l’interpréteur, les versions Python et pytest, le framework, les compteurs `collected`, `passed`, `failed`, `skipped` et `errors`, les erreurs et les codes de retour de chaque étape. La collecte produit son propre rapport. Le rapport JUnit de l’exécution fournit les résultats individuels, leurs durées et les traces disponibles.

Chaque dossier d’export contient `result.json`, `environment.json`, `stdout.txt`, `stderr.txt` et les rapports JUnit valides disponibles. Lorsque les deux étapes ont été lancées, les logs de collecte sont conservés séparément. Le runner redirige les sorties pytest gérées et les fichiers temporaires hors du projet, désactive le cache pytest et la génération de bytecode, construit l’environnement enfant à partir de variables autorisées et masque les secrets reconnaissables avant de publier les résultats.

`--persist` conserve l’analyse et les résultats par test via le stockage SQLite existant. La CLI affiche `analysis_id` après l’exécution. La relecture s’effectue depuis une autre session PowerShell avec le même chemin de stockage.

`--diagnose` active la persistance et exécute le diagnostic après pytest. Une analyse déjà enregistrée peut aussi être diagnostiquée séparément avec `testrepair diagnose <id-analyse>`. [Commande diagnose et mode IA](FAILURE_DIAGNOSIS.md)

```powershell
testrepair history --storage-dir $storage
$analysisId = Read-Host 'Identifiant indiqué par history'
testrepair show $analysisId --storage-dir $storage
testrepair summary $results
```

## Interpréter les erreurs

- `tests_passed` et `tests_failed` indiquent une exécution avec un rapport exploitable. Un test qui échoue conserve sa trace pytest et son code de retour.
- `no_tests` indique une sélection vide. `collection_error` concerne le chargement des tests. Les erreurs d’import, les modules manquants et l’absence de pytest sont précisés dans `error_kind`.
- `report_error` signale un rapport invalide ou absent. En cas d’échec ou de rapport incomplet, les sorties disponibles restent dans les artefacts. Les rapports et logs sont plafonnés en taille.
- Un délai dépassé renvoie le code CLI `124`. Une interruption renvoie `130`. Le runner tente d’arrêter le sous-processus et les descendants accessibles. Les codes de retour des processus restent dans les informations par étape.

Une inspection Git relève la branche, HEAD et l’état observé. Le mode copie enregistre aussi les chemins original et isolé, les exclusions et l’état de nettoyage. Un test qui exige un service externe, une variable sensible, une bibliothèque ou une configuration spécifique dépend de l’environnement qui lui est fourni. [Inspection Git](PROJECT_INSPECTION.md) · [Stockage SQLite](DATA_STORAGE.md)
