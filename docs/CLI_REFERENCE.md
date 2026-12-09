# Référence de la CLI

Depuis le dépôt TestRepair AI, active l’environnement virtuel ou utilise `.\.venv\Scripts\testrepair.exe`. Après activation, `testrepair` accepte un projet depuis n’importe quel dossier. En PowerShell, mets entre guillemets les chemins littéraux qui contiennent des espaces. Utilise le même `--storage-dir` pour chaque commande.

## Vérifier l’environnement et inspecter un projet

`doctor [chemin] [--storage-dir <dossier>] [--json]` inspecte l’installation, Python, pytest, les dépendances, SQLite, les répertoires, Git, les marqueurs du projet, la configuration locale des fournisseurs et le daemon Docker local. Les statuts sont `OK`, `WARNING`, `ERROR` et `NOT CONFIGURED`. La commande renvoie `1` si un contrôle obligatoire donne `ERROR` et `0` autrement. Le champ `connectivity: not_checked` indique que le fournisseur n’a pas été sollicité.

`detect <chemin>` affiche les marqueurs détectés. `inspect <chemin> [--base <ref>] [--head <ref>] [--storage-dir <dossier>]` ajoute l’état Git et enregistre une analyse en attente pour un projet reconnu. `show` et `history` retrouvent cet identifiant. [Détection et Git](PROJECT_INSPECTION.md)

## Exécuter et diagnostiquer

`analyze <chemin> [--timeout <secondes>] [--storage-dir <dossier>]` exécute un projet Python ou Java de confiance en copie et persiste les résultats et le diagnostic déterministe. Le dossier de résultats est `<stockage>/results` par défaut. `--results <dossier>` le redéfinit. Le stockage et les résultats doivent se trouver hors du projet et de son dépôt Git.

Pour Python, `--python` permet de choisir l’interpréteur. Pour Java, utilise `--build-tool maven|gradle` si nécessaire et `--java-home` pour choisir le JDK. `--java-test`, `--java-module` et `--integration-tests` contrôlent la sélection. `run-project` exige `--workspace copy` pour Java. [Adaptateur Java](JAVA_ADAPTER.md)

`--test-path` limite la collecte à un fichier, dossier ou identifiant pytest. `--requirements-glob` remplace la liste des motifs documentaires, avec un argument par motif. `--keep-workspace` conserve la copie. `--exclude` et `--no-default-excludes` contrôlent les exclusions. La référence d’une analyse de base du même projet peut être passée à `analyze` ou `diagnose` via `--base-analysis-id`. Pour une validation de non-régression concluante, la référence avant patch doit couvrir la suite complète. [Options pytest](PROJECT_TEST_RUNS.md) · [Diagnostic et base/head](FAILURE_DIAGNOSIS.md)

`run-project <chemin>` conserve les modes `--workspace direct` et `--workspace copy`. Utilise `--persist` pour enregistrer l’exécution ou `--diagnose` pour l’enregistrer et la diagnostiquer. `diagnose <id>` fonctionne aussi sur une exécution enregistrée. `--execution-id` sélectionne l’exécution et `--summary` affiche un résumé. [Guide utilisateur](USER_GUIDE.md)

`analyze` et `run-project` renvoient `0` en cas de réussite et le code pytest disponible en cas d’échec. `124` signale un délai dépassé et `130` une interruption. Pour interrompre une commande synchrone active, utilise `Ctrl+C` dans son terminal. `run`, `run-all`, `verify`, `summary` et `report --results ... --labels ...` servent au benchmark.

## Revoir et valider un correctif

- `patch generate <id-analyse> [--diagnosis-id <id-diagnostic>]` produit un diff lorsque l’observation, l’exigence et la portée l’autorisent, ou enregistre une abstention.
- `patch show <id-patch>` restitue la proposition et l’historique en JSON. `patch review <id-patch>` présente le diff et les garde-fous.
- `patch approve <id-patch>` ou `patch reject <id-patch>` enregistre la décision. `--note` ajoute une justification locale. Une proposition approuvée peut encore être rejetée avant l’application.
- `patch apply <id-patch>` exige l’approbation et vérifie les empreintes. Il écrit dans la copie sous `repairs/<patch-id>/workspace`.
- `validate <id-patch> --trust-project [--timeout <secondes>]` exécute les étapes ciblée et complète dans des copies avec les permissions du compte courant. Pour Java, une compilation séparée précède les tests. [Validation Java](JAVA_VALIDATION.md)
- `patch export <id-patch> [--output <fichier>]` restitue le diff unifié vérifié. Sans `--output`, il écrit sur stdout. Avec un chemin, il crée un fichier neuf hors du projet, du dépôt Git et des copies de réparation gérées. [Sécurité](SECURITY.md)

## Consulter l’historique et les rapports

`history` affiche la date UTC, le projet, le chemin et les états disponibles dans SQLite. `--project` filtre par sous-chaîne du nom ou du chemin. `--status` filtre l’état de l’analyse, par exemple `completed`. Le résultat d’exécution est un champ séparé. Il privilégie la dernière exécution `head` quand elle existe. `--origin external|benchmark`, `--order newest|oldest`, `--limit`, `--offset` et `--json` complètent la consultation. `show <id-analyse>` restitue l’enregistrement, les exécutions et les références des artefacts.

`report <id-analyse>` restitue le rapport agrégé en JSON ou en Markdown avec `--format markdown`. `--patch-id` sélectionne une proposition et `--execution-id` une exécution. `--output-dir <dossier>` écrit `report.md`, `report.json`, `diagnosis.json` et `validation.json`. La sortie contient `proposed-fix.diff` si le diff est disponible et vérifié. Les fichiers manquants ou altérés sont signalés dans le rapport. Choisis un emplacement d’export sans fichiers de même nom.

`report --analysis-id <id-analyse>` conserve le rapport de diagnostic seul. Avec `--repair`, il affiche le rapport agrégé. `--repair-output` reste un alias de `--output-dir`. [Stockage](DATA_STORAGE.md)

## Codes de sortie de la réparation

- `0` indique que la commande a abouti. Pour `validate`, il indique une validation complète concluante.
- `1` indique une erreur de commande ou une validation en échec.
- `3` indique une abstention à la génération, une erreur d’environnement ou une validation non exécutée.
- `4` indique que les garde-fous de génération ont rejeté la proposition.
- `124` indique le délai dépassé et `130` une interruption.
