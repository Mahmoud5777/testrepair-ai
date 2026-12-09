# Jalons 9 et 10 — Tests, diagnostic et réparation Java

## Audit et architecture

Le Jalon 8 avait livré 451 tests réussis, deux ignorés faute de Maven et un parcours Python persistant en copie. Cette mesure a servi de référence. Elle appartient à la validation du Jalon 8. L’audit Java a retrouvé le lanceur de benchmark historique, l’adaptateur externe capable de lancer un build hors ligne, un parseur JUnit minimal et la réparation avec revue réservée à Python. [Rapport du Jalon 8](MILESTONE_8_VALIDATION_REPORT.md) · [Architecture](ARCHITECTURE.md)

Le travail a d’abord validé l’adaptateur sur Maven et Gradle natifs, puis étendu le diagnostic et le cycle de réparation. Le moteur réutilise `ExternalTestRunner`, le magasin SQLite, le contrat Pydantic de diagnostic, le parseur strict de diff, les décisions de revue, l’application vérifiée et les rapports. La migration `0004` ajoute des métadonnées JSON aux exécutions et aux cas de test existants. Une copie de l’historique Python du Jalon 8 a migré de `0003` à `0004` puis restitué l’analyse `c244e5f0aabf4e0caf8f890158abc0b0` avec ses six cas et son diagnostic `no_failures`.

## Jalon 9 — Validation de l’adaptateur

Sous Windows, avec le JDK Eclipse Temurin 17.0.18, Maven 3.9.12 et Gradle 8.10.2 ont exécuté des fixtures multi-modules indépendantes et leurs tests JUnit Jupiter **5.11.4**. Les dépendances ont été préparées avec le build de ces fixtures dans des caches temporaires. TestRepair a ensuite utilisé `-o` ou `--offline`. Les sorties ont été produites par les outils natifs.

- **Maven installé.** Le build complet a produit trois tests réussis dans deux modules, dont un test Failsafe. La sélection `lab.AppTest#passes` dans `app` a produit un seul résultat Surefire réussi. La relecture SQLite a confirmé les fichiers de rapport et le répertoire d’exécution.
- **Gradle installé.** Le build complet a produit deux tests réussis dans deux modules. `:app:test --tests lab.AppTest.passes` a produit un seul résultat Gradle réussi. La relecture SQLite a conservé la provenance du cas.
- **Gradle Wrapper.** Le wrapper Gradle 8.10.2 de la fixture a été préféré au lanceur installé. L’analyse ciblée `7402c49c08174265bcf82dfa0ee06333` a enregistré un test réussi et `launcher=wrapper`.
- **Intégrité et point de passage.** Les empreintes des deux projets multi-modules étaient identiques avant et après leurs exécutions. Les 24 tests de détection, collecte et classification ainsi que les 27 tests ciblés de compatibilité du point de passage ont réussi avant le développement de la réparation. [Tests de l’adaptateur](../tests/integration/test_java_adapter.py)

Surefire, Failsafe et Gradle convergent vers `CaseRecord`. L’adaptateur conserve les résultats valides avec le module, la tâche, le fichier et la suite de provenance. Il signale les fichiers mal formés, les entrées illisibles et les doublons exacts. Les rapports partiels restent consultables lors d’un arrêt. Les tests distinguent la compilation, les dépendances, l’absence de JDK ou de lanceur, la configuration, la découverte, les échecs JUnit, les artefacts manquants et l’interruption. [Adaptateur et options](JAVA_ADAPTER.md)

## Jalon 10 — Diagnostic, garde-fous et validation

Tree-sitter 0.25.2 et sa grammaire Java 0.23.5 fournissent les signatures, déclarations, annotations et expressions. Une observation relie la classe, la méthode et la ligne d’une trace JUnit à l’assertion et au code versionné dans la copie. Le moteur partagé utilise aussi la valeur de l’échec, les exigences documentées et les références Git disponibles. Les diagnostics sont enregistrés par exécution et distinguent `bug_probable`, `test_obsolete`, `uncertain` et le statut technique `environment_error`. [Diagnostic](JAVA_DIAGNOSIS.md)

Le générateur `literal_java_ast` reconstruit un unique changement de valeur dans un fichier existant. Le garde-fou analyse le résultat complet avec Tree-sitter et vérifie que le diff ne dépasse pas ce changement. Les fixtures démontrent le refus d’une traversée de chemin, d’un diff illisible, d’une suppression, désactivation ou tautologie de test, d’un bloc qui intercepte une exception sans la traiter, d’un changement de descripteur et d’une édition hors portée. L’application requiert une approbation enregistrée et utilise une copie dont l’empreinte est vérifiée. [Réparation](JAVA_REPAIR.md)

La validation compile, exécute la cible et lance la suite complète dans trois copies. Elle compare les identités de test, détecte les régressions et conserve les résultats non concluants, les échecs techniques et les erreurs de compilation. Les tests automatisés incluent les cas où le test ciblé reste rouge, où la compilation casse et où le test ciblé devient vert alors qu’un autre test régresse. [Validation](JAVA_VALIDATION.md) · [Tests de réparation](../tests/integration/test_java_repair.py)

### Validation Spring Boot sur une révision publique

Le projet `spring-guides/gs-spring-boot`, sous licence Apache-2.0 pour le code, a été récupéré au commit `38a8f98982d8055279709e1db1278d48be562412`. Le sous-projet `complete` utilise Spring Boot **4.0.10**, Maven Wrapper **3.9.16**, Surefire **3.5.6**, JUnit Jupiter **6.0.3** et le JDK **17.0.18**. Les fichiers sources, les tests, le descripteur et la configuration du wrapper ont été examinés pour la décision de confiance. La préparation du cache a exécuté le build dans une copie distincte, avec un cache Maven dédié. Le clone upstream est resté propre. [Projet et révision](https://github.com/spring-guides/gs-spring-boot/tree/38a8f98982d8055279709e1db1278d48be562412)

- **Révision upstream intacte.** L’analyse `fe118189c2844c39a448f5324e367ee7` a compilé le projet et réussi les deux tests sous Surefire.
- **Copie dérivée avec défaut introduit.** Dans une fixture distincte, le retour de `HelloController.index()` a été changé en `"Incorrect greeting"`. Un test JUnit d’appel direct et une exigence reprenant la salutation publiée ont été ajoutés à cette fixture. Le build réel a exécuté trois tests et ils ont tous échoué. L’analyse `0966acca57394889ad0b7a54fe2b9d0d` a établi un `bug_probable` sur le test direct et deux `uncertain` sur les appels MVC. Le défaut a été introduit pour éprouver le parcours.
- **Proposition et revue.** Le patch 1 change seulement le littéral du contrôleur. Les sept garde-fous ont réussi. L’application avant approbation a retourné `1`. Le script de validation a examiné le diff et utilisé la commande explicite d’approbation sur cette fixture. L’application en copie a retourné `0`. La validation sans `--trust-project` a été refusée.
- **Validation native.** `test-compile` a réussi, puis le test direct ciblé a réussi et les trois cas de la suite complète sont passés. Les identifiants SQLite de ces étapes sont 3, 4 et 5. Le rapport indique `validated`, zéro régression et `original_integrity=unchanged`.
- **Relecture et intégrité.** Des processus séparés ont retrouvé le diagnostic, le diff, la revue, les résultats et le statut dans SQLite. Le JSON exporté correspond à la sortie CLI et le diff exporté est identique à celui du bundle. Le manifeste SHA-256 des 83 fichiers du clone est resté `1df4b12bf402b3b404f8ab498db5baa0a624fed1530eab10b3f9225b568ea85a` pendant la démonstration. Les 16 fichiers de la fixture sont restés au SHA-256 de manifeste `d875e1d0977b1dd44639c1bd441b2e4855f8553281562b52fe41a2607a804c03`. Le `git status --porcelain` du clone est resté vide.

### Validation Spring Boot avec JUnit 5

La révision Apache-2.0 `94702dfa58601a1653f1e1f21ad4903a1716117e` du même projet public utilise Spring Boot **3.3.0**, JUnit Jupiter **5.10.2**, Surefire **3.2.5** et Maven Wrapper **3.9.4** sur le JDK **17.0.18**. Elle a été récupérée dans un clone distinct, relue, puis autorisée pour la même procédure avec un cache Maven et un cache de wrapper séparés. [Projet et révision](https://github.com/spring-guides/gs-spring-boot/tree/94702dfa58601a1653f1e1f21ad4903a1716117e)

- Le projet intact a réussi le cas choisi par la phase Maven `test` dans l’analyse `ef061a3c45b04c159eb7c9e044712112`. Le fichier `HelloControllerIT.java` est compilé avec les tests et le POM upstream laisse son exécution hors de la sélection Surefire de cette phase.
- Le défaut de salutation introduit dans une copie a fait échouer le test MVC et le test direct ajouté. L’analyse `bb371c774d3c40509efd238d8421dfea` a enregistré `bug_probable` pour le test direct et `uncertain` pour le test MVC.
- Le patch 1 a passé les sept contrôles, puis l’application a été refusée avant l’approbation explicite. La validation 1 a réussi la compilation, **1 test ciblé** et **2 tests de la suite complète**, sans régression. Le rapport et le diff ont été relus et exportés dans des processus séparés.
- Les manifestes avant/après de la démonstration ont conservé les 96 fichiers du clone au SHA-256 `935fb4b4756d57283d2765eef5aff8ad7e28c17e0577e3ab60968f32710c0ffc` et les 17 fichiers de la fixture au SHA-256 `3ce4b59f41af31e8be7901721ee76e8e440252c1e7733fe2a11951ccfccb7489`. Le clone est resté propre.

### Correction d’un test obsolète avec JUnit 5

Une fixture Git indépendante a exécuté Maven 3.9.12 et JUnit Jupiter 5.11.4. Le test réussissait au commit `3f2e0557ae7149a968c768e5baff1a0d8571a448`. Au commit `a54692ea918a0a71752e13ee4338de164f61da27`, l’exigence et l’implémentation sont passées de 1 à 2. `analyze --base-analysis-id` a produit `test_obsolete` pour l’analyse `1a9c645494824595a66f959504e3f97c`. Le diff a uniquement changé l’attente JUnit de 1 à 2. Après approbation, la compilation, la cible et la suite complète ont réussi. Les empreintes de la fixture et l’état Git sont restés identiques.

## Reproduire les commandes

La validation a utilisé une installation éditable dans le venv de validation Python **3.13.2**, pytest **9.1.1**, TestRepair **1.0.0** et Git **2.47.0.windows.1**. Tree-sitter et sa grammaire ont été installés depuis des roues téléchargées dans un répertoire temporaire. L’installation éditable et `pip check` ont réussi. [Installation](INSTALLATION.md)

```powershell
& $python -m pip download --only-binary=:all: --dest $wheelhouse tree-sitter==0.25.2 tree-sitter-java==0.23.5
& $python -m pip install --no-index --find-links $wheelhouse tree-sitter==0.25.2 tree-sitter-java==0.23.5
& $python -m pip install --no-index --no-build-isolation --no-deps -e .
& $python -m pip check
```

Les variables `$project`, `$storage`, `$jdk`, `$mavenRepo` et `$gradleCache` désignent des chemins absolus. La copie de travail, le stockage et les caches préparés ont été séparés des sources. La sonde Maven multi-module a utilisé la phase `verify` par détection de Failsafe. Les commandes de l’adaptateur ont été lancées depuis un dossier indépendant des projets.

```powershell
$env:TESTREPAIR_MAVEN_REPOSITORY = $mavenRepo
$env:GRADLE_USER_HOME = $gradleCache
testrepair detect $project
testrepair run-project $project --workspace copy --persist --java-home $jdk --timeout 160 --storage-dir $storage
testrepair run-project $project --workspace copy --persist --java-home $jdk --timeout 160 --storage-dir $storage --java-module app --java-test 'lab.AppTest#passes'
testrepair show $analysisId --storage-dir $storage
```

Pour Spring Boot, indique le cache de la distribution du wrapper préparé avec le build de confiance. Exécute l’analyse sur la révision intacte, puis sur la fixture dérivée. La seconde exécution produira un identifiant différent et le code de sortie `1` des tests en échec.

```powershell
$env:TESTREPAIR_MAVEN_WRAPPER_HOME = $mavenWrapperCache
testrepair analyze $source --build-tool maven --java-home $jdk --storage-dir $storage --timeout 140
testrepair analyze $derived --build-tool maven --java-home $jdk --storage-dir $storage --timeout 140
testrepair report --analysis-id $analysisId --storage-dir $storage
testrepair patch generate $analysisId --diagnosis-id $diagnosisId --storage-dir $storage
testrepair patch review $patchId --storage-dir $storage
testrepair patch apply $patchId --storage-dir $storage
testrepair patch export $patchId --output $diff --storage-dir $storage
testrepair patch approve $patchId --note 'Validation fixture: reviewed single documented greeting literal' --storage-dir $storage
testrepair patch apply $patchId --storage-dir $storage
testrepair validate $patchId --storage-dir $storage
testrepair validate $patchId --trust-project --timeout 220 --storage-dir $storage
testrepair history --project $projectName --json --storage-dir $storage
testrepair report $analysisId --patch-id $patchId --output-dir $bundle --storage-dir $storage
```

Le premier `patch apply` et le premier `validate` sont les deux contrôles négatifs. Les commandes réelles et les codes de sortie figurent aussi dans les preuves JSON. Le parcours du test obsolète a utilisé `analyze $project --timeout 120`, puis `analyze $project --timeout 120 --base-analysis-id $baseId` dans le même stockage. Sa validation a utilisé `validate $patchId --trust-project --timeout 150`.

## Fichiers livrés

- **Nouveaux modules.** `src/testrepair/analysis/java_project.py`, `java_source.py`, `java_evidence.py`, `src/testrepair/pipeline/java_reports.py`, `src/testrepair/repair/java_patch.py` et `src/testrepair/persistence/migrations/versions/0004_execution_details.py`.
- **Intégration partagée.** `src/testrepair/cli.py`, `doctor.py`, `analysis/project_detector.py`, `git_analyzer.py`, `diagnostic_inputs.py`, `diagnostic_service.py`, `failures.py`, `python_comparison.py`, `python_diagnosis.py`, `pytest_evidence.py`, `persistence/junit.py`, `models.py`, `store.py`, `pipeline/external_junit.py`, `external_runner.py` et `repair/{application,cli,generator,guardrails,reporting,service,validation}.py`.
- **Configuration et tests.** `pyproject.toml`, `requirements.lock`, `tests/integration/test_java_adapter.py`, `test_java_repair.py` et adaptation de `test_controlled_workspace.py` aux métadonnées Java. Dans les quatre POM de S17 et S18, Surefire 2.22.3 a été remplacé par 3.5.2. Maven Central ne distribue pas le premier artefact. La version disponible permet d’exercer leurs assertions Java historiques.
- **Guides.** [README](../README.md) · [Référence CLI](CLI_REFERENCE.md) · [Vue multi-langage](multi-language.md) · [Adaptateur](JAVA_ADAPTER.md) · [Diagnostic](JAVA_DIAGNOSIS.md) · [Réparation](JAVA_REPAIR.md) · [Validation](JAVA_VALIDATION.md)

## Limites et sécurité

Les builds gardent les droits, le réseau et l’accès hôte du compte courant. Le profil temporaire et la liste d’environnement limitent les informations transmises. Une isolation système exige un environnement dédié avec des permissions, des volumes et un réseau contrôlés. Les wrappers restent du code du projet. Un wrapper standard peut récupérer une distribution avant l’activation du mode hors ligne du build si son cache est vide. Les essais ont préparé leurs caches à part. Les traces Java sont relues et les correctifs Java sont proposés localement. Les tests fournisseurs de la suite sont simulés.

La détection statique ne résout pas tous les profils Maven, builds Gradle composites, tâches non conventionnelles et mises en page dynamiques. Les sous-modules déclarés statiquement sont pris en charge. Les correctifs sont limités aux retours littéraux et aux attentes `assertEquals` vérifiables par la syntaxe, la trace et l’exigence. Les appels dynamiques, les tests HTTP ou MVC et les chaînes AssertJ/Mockito peuvent être signalés dans le diagnostic sans fournir un changement sûr. Les sources sont inspectées en UTF-8 et la capture est bornée. Les commandes POSIX et les autres versions de JDK n’ont pas été vérifiées pendant cette campagne Windows.

## Suite complète et régression Python

La dernière exécution a terminé avec **479 réussites, 0 échec, 0 erreur et 0 test ignoré en 350,25 s**. Les 451 réussites du Jalon 8 sont préservées. Les deux cas Maven historiques de S17 et S18 ont été exécutés et réussissent. La suite contient 26 nouveaux cas, y compris deux parcours natifs JUnit Jupiter 5.11.4 qui exécutent le build Maven ou Gradle, diagnostiquent un échec, appliquent un correctif approuvé, compilent et relancent la cible et la suite complète.

La première suite complète a signalé un défaut de lecture des traces Gradle contenant le préfixe de chargeur de classes `app//`. Le lecteur de traces reconnaît ces préfixes et les traces de modules. Deux tests ciblés complètent le parcours Gradle natif. Après correction, les tests ciblés de l’adaptateur et de la réparation ont donné 24 réussites, avec les deux essais natifs exécutés dans la suite complète.

`testrepair verify --scenarios scenarios` a confirmé les **12 résultats S01–S12** avec le code de sortie `0`. `git diff --name-only -- scenarios` était vide. La suite de régression couvre aussi les verdicts simulés attendus et les parcours historiques pytest de collecte, diagnostic, réparation, approbation et rapport. [Références](../tests/scenarios/test_reference_validation.py)

La suite a utilisé le lanceur temporaire `python -B pytest_offline.py`, qui appelle `pytest.main(["-q", "-ra", "-p", "no:cacheprovider"])` et bloque les connexions sortantes du processus Python de test. Maven et Gradle ont utilisé les caches préparés et leurs options hors ligne. Le lancement équivalent avec le venv actif utilise les variables ci-dessous et le JDK, Maven et Gradle dans le `PATH`.

```powershell
$env:TESTREPAIR_JAVA_NATIVE = '1'
$env:PYTEST_DISABLE_PLUGIN_AUTOLOAD = '1'
$env:TESTREPAIR_PROVIDER_ORDER = ''
$env:TESTREPAIR_MAVEN_REPOSITORY = $mavenRepo
$env:GRADLE_USER_HOME = $gradleCache
$env:MAVEN_OPTS = "-Dmaven.repo.local=$mavenRepo"
$env:MAVEN_ARGS = "-o -s $safeSettings -gs $safeSettings"
& $python -B -m pytest -q -ra -p no:cacheprovider
& $python -B -m testrepair.cli verify --scenarios scenarios
```

## Critères d’acceptation vérifiés

### Jalon 9

1. **Maven.** Descripteurs, wrappers et modules détectés. Build installé et wrapper vérifiés nativement.
2. **Gradle.** Détection Groovy et Kotlin avec modules. Build installé et wrapper vérifiés nativement.
3. **JUnit 5.** Jupiter 5.11.4 exécuté sous Maven et Gradle avec résultats rouges et verts.
4. **Surefire.** Provenance, classe, test, résultat, message et trace relus depuis les rapports natifs.
5. **Failsafe.** Un test d’intégration exécuté en plus des deux tests unitaires de la fixture Maven.
6. **XML Gradle.** Agrégation native de deux modules et sélection d’un test.
7. **Multi-modules.** Exécutions complètes et ciblées sur deux réacteurs. Les limites des dispositions dynamiques sont documentées.
8. **Normalisation.** `CaseRecord` et les exécutions communes conservent les résultats et les métadonnées Java.
9. **Persistance.** `show` relit SQLite dans un autre processus et la migration conserve l’historique Python.
10. **CLI.** Détection, inspection, lancement et rapport utilisent les commandes existantes.
11. **Erreurs techniques.** Tests d’erreurs de compilation, de dépendances, de configuration, de découverte, d’outils, de rapport, de délai et d’interruption.
12. **Validation native.** Windows, JDK 17, Maven et Gradle vérifiés. Les chemins testés contiennent des espaces.

### Jalon 10

1. **Analyse source.** Déclarations, constructeurs, imports, signatures et lignes via Tree-sitter.
2. **Tests JUnit 5.** Annotations, appels d’assertion et correspondance des traces vérifiés.
3. **Diagnostic avec preuves.** Résultat, valeurs observées, extraits, exigences et Git conservés.
4. **Catégories.** `bug_probable`, `test_obsolete` et `uncertain` vérifiés.
5. **Statut technique.** Les erreurs d’environnement et de compilation restent séparées des catégories métier.
6. **Patch source.** Proposition minimale appliquée et validée sur le projet Spring Boot dérivé et les fixtures natives.
7. **Patch de test.** Nouveau littéral attendu validé sous Maven après comparaison de deux commits.
8. **Garde-fous.** Syntaxe, chemins, secrets, fichier autorisé, portée, assertions, désactivation et suppression contrôlés.
9. **Approbation.** Tentative d’application refusée avant approbation. Décision sauvegardée.
10. **Application.** Copie vérifiée, diff exact et original préservé.
11. **Compilation.** Maven `test-compile` et Gradle `testClasses` exécutés. Échec de compilation différencié dans les tests.
12. **Cible.** Les résultats ciblés ont été vérifiés avec leurs identités et rapports.
13. **Suite complète.** Le résultat complet décide de la réussite, avec comparabilité contrôlée.
14. **Régressions.** La fixture de validation détecte un autre test rouge après le succès ciblé.
15. **Rapports.** Markdown, JSON, diff et relecture SQLite vérifiés dans des processus distincts.
16. **Spring Boot.** Projet public sous Apache-2.0 exécuté intact et parcours complet exercé sur une copie dérivée avec défaut explicite.

### Régression Python

1. **Suite historique.** Les tests Python existants ont réussi.
2. **CLI.** L’exécution Python, l’historique et les rapports sont couverts par la suite.
3. **Diagnostic.** Les preuves et catégories Python gardent leur couverture.
4. **Réparation.** Les tests Python de revue, d’application et de validation réussissent.
5. **S01–S12.** Les résultats du benchmark correspondent aux références.

## État final

Le contrôle du dépôt a été effectué sur `chore/hygiene` au commit de départ `c475837`. `git diff --check` a terminé avec le code `0` et les liens locaux des huit documents vérifiés sont valides. Les preuves de la campagne Windows du 9 décembre 2026 sont sous `%TEMP%\trj-4050be28`, notamment `final-suite.log`, `run adapter/summary.json`, `Spring repair proof/reports`, `Spring 5 repair proof/reports` et `Maven obsolete proof/summary.json`.

**MILESTONES 9 AND 10 COMPLETE**
