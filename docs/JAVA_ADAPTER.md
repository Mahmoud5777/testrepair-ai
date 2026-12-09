# Exécuter des tests Java avec TestRepair AI

Prépare un JDK qui satisfait le projet, puis rends son `bin` accessible ou passe `--java-home <dossier>`. TestRepair vérifie la présence de `java` et `javac`. La validation native a utilisé le JDK Temurin 17.0.18, Maven 3.9.4, 3.9.12 et 3.9.16, et Gradle 8.10.2. [Validation](MILESTONE_9_10_VALIDATION_REPORT.md)

## Détection et choix du build

`detect` et `inspect` lisent les descripteurs, les wrappers, les chemins source/test, les modules déclarés et les marqueurs Spring Boot et JUnit 5. Le champ `java.status` indique `ready`, `ambiguous` ou `incomplete`. La version Java est indiquée si une configuration statique fournit une valeur identifiable. Les profils Maven activés dynamiquement, les builds Gradle composites, les chemins configurés par script et les catalogues de versions peuvent limiter ces métadonnées.

Si Maven et Gradle sont tous deux présents, sélectionne `--build-tool maven` ou `--build-tool gradle`. La détection est statique. L’exécution choisit le wrapper exécutable de la copie, puis cherche un lanceur installé dans le `PATH` lorsqu’aucun wrapper utilisable n’est présent.

```powershell
$project = Read-Host 'Chemin du projet Java de confiance'
$storage = Join-Path $env:LOCALAPPDATA 'TestRepairAI'
testrepair detect $project
testrepair inspect $project --build-tool maven --storage-dir $storage
testrepair run-project $project --workspace copy --build-tool maven --persist --timeout 180 --storage-dir $storage
```

Utilise `analyze` pour exécuter et diagnostiquer en une commande. Le stockage et les résultats se placent hors du projet et de son dépôt Git. Les chemins contenant des espaces sont acceptés. Le lanceur Windows refuse les métacaractères de commande dans les arguments d’un fichier batch. [Parcours de réparation](JAVA_REPAIR.md)

## Tests ciblés et modules

- Maven lance `test` et collecte Surefire. Il lance `verify` avec `--integration-tests` ou si une exécution Failsafe est détectée pour un lancement complet. `--java-test 'lab.RatesTest#checksRate'` sélectionne une méthode. Ajoute `--java-module app` pour cibler un module Maven, ou `--integration-tests` pour utiliser le filtre Failsafe et la phase `verify`.
- Gradle lance `test`, ou `test integrationTest` lorsque la tâche d’intégration est sélectionnée. Pour cibler un test dans un projet multi-module, indique le module relatif détecté. `--java-module app --java-test 'lab.RatesTest#checksRate'` donne `:app:test --tests lab.RatesTest.checksRate`.
- Les filtres acceptent une classe simple ou qualifiée et une méthode facultative. Les suites paramétrées ou imbriquées passent par le filtre de méthode lorsque le lanceur peut les sélectionner. Les cas individuels enregistrés restent la preuve que le test attendu a été trouvé.

## Dépendances et permissions

Maven et Gradle exécutent le build en mode hors ligne. Prépare leurs dépendances avec le build du projet dans un environnement de confiance. Maven utilise `TESTREPAIR_MAVEN_REPOSITORY` ou le répertoire `.m2/repository` du profil. TestRepair fournit des fichiers de paramètres Maven vides et un profil temporaire. Pour réutiliser une distribution Maven Wrapper préparée, indique son cache avec `TESTREPAIR_MAVEN_WRAPPER_HOME`. Gradle utilise un `GRADLE_USER_HOME` absolu dédié si fourni, sinon un répertoire temporaire. Utilise un cache Gradle préparé sans secrets ni scripts d’initialisation privés. Un wrapper standard peut récupérer sa distribution avant de transmettre les options hors ligne, selon son contenu et son cache.

TestRepair transmet les variables nécessaires au lancement, dont le `PATH` et le JDK, depuis une liste autorisée. Les projets et builds exécutés gardent les permissions, les ressources hôte et le réseau accessibles au compte courant. `Ctrl+C` interrompt une commande synchrone active. [Sécurité](SECURITY.md)

## Rapports et erreurs

L’adaptateur collecte les fichiers `TEST-*.xml` nouveaux ou modifiés dans la copie, y compris dans les sous-modules et les dossiers de sortie personnalisés. Il reconnaît les sorties Maven Surefire, Maven Failsafe et Gradle. Le XML agrégé et les logs sont conservés dans le même stockage que les résultats pytest. Les résultats individuels gardent le nom, la classe quand elle est fournie, le statut, la durée, le message, la trace et l’origine du rapport. Le nom de méthode est conservé si le XML le fournit. Un échec peut aussi être relié à une méthode par sa trace. [Diagnostic Java](JAVA_DIAGNOSIS.md)

Un fichier vide, mal formé ou manquant est signalé. Les cas lisibles restent disponibles si un autre fichier est altéré ou si le build est interrompu. Les fichiers strictement identiques de même module et tâche sont signalés comme doublons. Une identité ambiguë entre résultats empêche de conclure à une validation complète.

Le JSON distingue les assertions en échec, les erreurs de test, la compilation, la résolution de dépendances, la configuration du build, la sélection ou découverte, les outils manquants, les rapports invalides et les arrêts. Consulte `error_kind`, les rapports et les journaux pour le détail. `show`, `history` et `report` relisent les données SQLite depuis un nouveau processus.
