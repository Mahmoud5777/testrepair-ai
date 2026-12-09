# Exécuter des tests dans un workspace contrôlé

`run-project --workspace copy` prépare une copie du projet courant et lance les tests de confiance depuis cette copie. Le même mécanisme sert aux projets pytest et aux builds Java Maven ou Gradle configurés pour JUnit 5. Le mode `direct` reste le comportement par défaut pour Python. Java utilise le mode `copy`.

## Commandes

```powershell
$storage = "$env:LOCALAPPDATA\TestRepairAI"
testrepair run-project "C:\Projects\Python App" --workspace copy --persist --storage-dir $storage
testrepair run-project "C:\Projects\Python App" --workspace copy --test-path "checks/test_api.py::test_load" --keep-workspace --exclude 'tmp/*'
testrepair run-project "C:\Projects\Java App" --workspace copy --build-tool gradle --timeout 120 --persist --storage-dir $storage
testrepair run-project "C:\Projects\Java App" --workspace copy --build-tool maven --java-home "C:\JDKs\jdk-21" --timeout 120
```

`--timeout` est un alias du délai historique `--pytest-timeout`. Le mode copie accepte `--keep-workspace`, `--exclude GLOB` (répétable) et `--no-default-excludes`. Sur un projet mixte, `--build-tool maven` ou `--build-tool gradle` sélectionne le descripteur Java pour `detect`, `inspect` et le runner en mode copie. [Commandes CLI](../src/testrepair/cli.py)

## Création et contenu de la copie

1. Le détecteur résout le chemin original et identifie les marqueurs du projet. L’inspection Git en lecture seule précède la copie. Elle relève le dépôt original, la branche, HEAD, le premier parent disponible, l’état courant et les chemins modifiés ou non suivis. Sans Git, les tests restent exécutables et la confiance de comparaison historique est réduite.
2. Le runner choisit un répertoire d’export en dehors du projet, du dépôt et de ses métadonnées Git identifiées. La copie se trouve dans `<results>/<run_id>/workspace`. La configuration et les ressources sont copiées depuis le système de fichiers courant. Les modifications non commitées, les non-suivis et les fichiers ignorés restent inclus selon les mêmes règles.
3. Le parcours copie les fichiers ordinaires avec leurs octets et leurs métadonnées prises en charge par `copy2`. Il ne charge pas en mémoire l’ensemble des fichiers. Les sources, données, modèles et rapports sous un dossier comme `build/`, `target/` ou `env/` restent admissibles. Un fichier utilisé via un chemin relatif demeure au même emplacement relatif dans la copie.

La copie n’est pas atomique. Pour obtenir un état cohérent, terminer les écritures concurrentes sur les fichiers nécessaires avant le lancement. Un build qui dépend de `.git` ou de chemins absolus vers des ressources externes nécessite une configuration compatible avec ce déplacement. [Copie et cycle de vie](../src/testrepair/pipeline/workspace.py) · [Provenance Git](../src/testrepair/pipeline/external_runner.py)

### Exclusions

- Les entrées `.git` sont exclues. Le lien d’un worktree ou d’un sous-module vers des métadonnées originales ne doit pas être réutilisé par la copie. Les autres fichiers Git, dont `.gitignore`, restent admissibles.
- Par défaut, le runner écarte les répertoires avec un marqueur `pyvenv.cfg` et les caches `__pycache__`, `.pytest_cache`, `.mypy_cache`, `.ruff_cache` et `.gradle`. `--no-default-excludes` conserve ces entrées. La sélection d’un interpréteur reste indépendante des fichiers copiés.
- `--exclude` reçoit un glob relatif à la racine avec des barres obliques. La comparaison est sensible à la casse. Les motifs `*`, `?` et `[]` sont supportés. `*` peut aussi correspondre à une barre oblique. Un dossier correspondant est ignoré avec son contenu. Citer le motif dans le shell, par exemple `--exclude 'exports/*.tmp'` ou `--exclude 'credentials'`.
- Les liens symboliques, jonctions, points de réanalyse et fichiers spéciaux rencontrés dans les entrées retenues arrêtent la copie avec un résultat `workspace_error`. On peut les exclure explicitement lorsqu’ils ne sont pas nécessaires aux tests.
- `workspace.excluded_paths` indique le chemin et la raison de chaque exclusion. Le nombre et la taille cumulée des fichiers copiés figurent aussi dans `workspace`.

La politique ne suppose pas qu’un fichier ignoré par Git est superflu. Par exemple, les fichiers `.env` et les jeux de données sont copiés s’ils sont ordinaires et admis par les règles. Les copies conservées et les exports doivent rester dans un emplacement approprié à la sensibilité du projet. [Règles de copie](../src/testrepair/pipeline/workspace.py)

## Python

La sonde de l’interpréteur, `pytest --collect-only` et l’exécution pytest utilisent la copie comme répertoire courant. pytest applique la configuration copiée et sa découverte habituelle. `--test-path` sélectionne un fichier, un dossier ou un nœud pytest du projet et le runner rebase ce chemin dans la copie.

`--python` sélectionne explicitement un interpréteur. À défaut, le runner réutilise le lanceur de l’environnement virtuel original reconnu, y compris un venv à nom non standard détecté par son `pyvenv.cfg`. Il ne lance pas un interpréteur à partir d’un venv copié. Sans venv détecté, le runner sonde les Python système, en tenant compte des contraintes déclarées. TestRepair AI requiert Python 3.11 ou ultérieur. Le runner externe accepte Python 3.8 ou ultérieur avec un pytest compatible déjà installé. Le mode choisi reste indépendant de pip, uv, Poetry ou d’un autre gestionnaire. Les paquets manquants sont signalés dans les résultats.

Un environnement editable, un fichier `.pth` ou une configuration de tests contenant un chemin absolu peut continuer à référencer le projet original. Pour éviter cette dépendance, utiliser une configuration et un interpréteur de confiance dont les imports et chemins s’appliquent à la copie. [Sélection de Python](../src/testrepair/pipeline/project_python.py) · [Résultats pytest](PROJECT_TEST_RUNS.md)

## Java

La détection reconnaît `pom.xml`, `build.gradle`, `build.gradle.kts`, `settings.gradle` et `settings.gradle.kts`. La configuration du build choisit les sources, les tests, les modules et la version de compilation. Le détecteur conserve la priorité aux marqueurs Python explicites dans un projet mixte. Lorsqu’il sélectionne Java et que les deux descripteurs sont présents, Maven est le choix par défaut. On peut rendre ce choix explicite avec `--build-tool`.

Le runner appelle un Maven ou Gradle déjà disponible sur le `PATH` en dehors du projet. Le JDK est sélectionné par `--java-home`, puis `JAVA_HOME`, puis `javac` sur le `PATH`. Le JDK et les caches de dépendances doivent être compatibles avec le build. Le runner lance `mvn -o -B -ntp test` ou `gradle --offline -Porg.gradle.java.installations.auto-download=false --no-daemon --console=plain -q test`. Les wrappers du projet ne sont pas lancés automatiquement. La résolution hors ligne des dépendances dépend des caches déjà disponibles. Un build en échec sans résultat de test exploitable est signalé comme erreur d’environnement.

Les tests sont ceux de la phase ou tâche `test`. `--test-path` et `--python` concernent pytest. Le runner Java collecte les fichiers JUnit `TEST-*.xml` nouveaux ou modifiés sous la copie, quelle que soit leur profondeur. Cela couvre les répertoires de rapports personnalisés. Les fichiers de rapports antérieurs inchangés restent disponibles dans la copie sans compter comme résultats du nouveau lancement. Une sortie réussie sans nouveau cas JUnit donne `no_tests`. [Sélection Java et rapports](../src/testrepair/pipeline/external_junit.py) · [Exécution JUnit](../src/testrepair/pipeline/external_runner.py)

## Résultats, délai et nettoyage

- `result.json` contient `project.path` et `workspace.original_path` pour l’original, puis `workspace.path` pour le répertoire d’exécution. Les métadonnées incluent le type de dépôt, le langage, le framework, l’interpréteur ou l’outil de build, l’heure de création et l’état de nettoyage.
- Le runner écrit `environment.json`, les sorties expurgées et le JUnit XML utilisable en dehors de la copie. `--persist` ou `--diagnose` conserve les observations dans SQLite. `show` expose les métadonnées sous `options.execution.workspace` et la provenance Git sous `options.git`. Le diagnostic peut relire les traces et résultats une fois la copie supprimée. Pour pytest, les traces absolues provenant de la copie sont rattachées aux chemins logiques du projet. Pour Java, le rapport présente les faits JUnit et les échecs reconnus, avec une analyse source qui reste centrée sur Python.
- Pour Python, le délai couvre collecte et exécution après la sonde. Pour Java, il couvre le sous-processus du build. La préparation de la copie est comprise dans la durée totale. En cas de délai ou d’interruption, le runner applique l’arrêt de processus existant et renvoie respectivement 124 ou 130. Un processus détaché peut survivre à l’arrêt selon le système et le lanceur.
- Par défaut, la copie est supprimée après une réussite, un échec, un délai ou une interruption gérée. `--keep-workspace` conserve une copie préparée, y compris pour examiner un échec. Une copie partielle fait l’objet d’un nettoyage. Si le nettoyage échoue, `cleanup_status` vaut `cleanup_failed` et le chemin reste dans le résultat. Les exports et l’historique sont conservés. [Historique](DATA_STORAGE.md) · [Diagnostic](FAILURE_DIAGNOSIS.md) · [Gestion du processus](../src/testrepair/pipeline/external_process.py)

## Limites de sécurité

**Une copie de travail ne constitue pas un bac à sable de sécurité.** Le processus s’exécute avec les droits du compte courant. Les tests, la collecte pytest, les plugins et les scripts de build peuvent accéder aux fichiers externes, au profil, aux informations d’identification et au réseau auxquels ce compte a accès. Ils peuvent aussi écrire via un chemin absolu. Les options hors ligne de Maven et Gradle portent sur la résolution du build. Exécuter des projets dont le code et l’environnement sont de confiance. [Environnement enfant](../src/testrepair/pipeline/external_process.py#L29)
