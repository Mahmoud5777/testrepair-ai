# Rapport d’implémentation du workspace contrôlé

Validation du 9 décembre 2026 dans le dépôt TestRepair AI, sous Windows. Le périmètre couvre la copie contrôlée, l’exécution et la relecture des résultats. Le Jalon 6 reste en attente.

## Audit d’architecture et changements

- Le runner externe précédent disposait de répertoires temporaires pour les rapports, mais le code du projet était exécuté dans la racine originale. `--workspace copy` donne maintenant la copie comme répertoire courant à la sonde Python, à pytest et au build Java. `--workspace direct` reste le mode Python historique, également choisi sans option. [Runner externe](../src/testrepair/pipeline/external_runner.py) · [Guide de lancement](CONTROLLED_WORKSPACE.md)
- La copie parcourt les fichiers présents sur disque. Les modifications suivies, les non-suivis et les fichiers ignorés suivent les mêmes règles de copie. Le stockage distingue le chemin original et la copie. L’état Git, la branche, HEAD et le premier parent disponible proviennent de l’inspection de l’original. Les règles d’exclusion sont documentées et chaque exclusion est consignée. [Copie](../src/testrepair/pipeline/workspace.py) · [Inspection Git](../src/testrepair/analysis/git_analyzer.py)
- Le chemin externe utilise le détecteur, l’exécuteur de sous-processus, le parseur JUnit, la persistance et les services de diagnostic déjà présents. Maven ou Gradle choisit ses propres répertoires de source, de test et de rapports. Le runner Java collecte les XML `TEST-*.xml` nouveaux ou modifiés dans la copie, avec une limite de taille. Les signatures de fichiers distinguent les rapports antérieurs inchangés. [Détection](../src/testrepair/analysis/project_detector.py) · [Java externe](../src/testrepair/pipeline/external_junit.py) · [Parseur partagé](../src/testrepair/persistence/junit.py)
- Les noms Retail et SLRResearchAI sont absents de `src/` et `tests/`. Les références S01–S12 du fournisseur simulé, les manifestes, `before/`, `after/`, la disposition Java de scénario et les garde-fous restent dans le parcours du benchmark. Les chemins conventionnels de rapports du benchmark sont indépendants de la découverte Java externe. [Benchmark simulé](../src/testrepair/pipeline/demo.py) · [Adaptateurs](../src/testrepair/pipeline/languages.py) · [Rapports JUnit du benchmark](../src/testrepair/pipeline/junit_runner.py)

## Fichiers

**Nouveaux fichiers**

- Sélection du JDK et de l’outil installé, arguments hors ligne et découverte de rapports Java. [external_junit.py](../src/testrepair/pipeline/external_junit.py)
- Fixtures temporaires Python, Git et Java. [test_controlled_workspace.py](../tests/integration/test_controlled_workspace.py)
- Guide d’exploitation et rapport d’implémentation. [CONTROLLED_WORKSPACE.md](CONTROLLED_WORKSPACE.md) · [CONTROLLED_WORKSPACE_IMPLEMENTATION_REPORT.md](CONTROLLED_WORKSPACE_IMPLEMENTATION_REPORT.md)

**Fichiers modifiés**

- Commandes CLI, options du workspace et résumé des résultats Java. [cli.py](../src/testrepair/cli.py)
- Cycle de vie de la copie et orchestration des deux frameworks. [workspace.py](../src/testrepair/pipeline/workspace.py) · [external_runner.py](../src/testrepair/pipeline/external_runner.py)
- Répertoire de sonde Python, environnement enfant et arguments du build Java partagés avec le benchmark. [project_python.py](../src/testrepair/pipeline/project_python.py) · [external_process.py](../src/testrepair/pipeline/external_process.py) · [junit_runner.py](../src/testrepair/pipeline/junit_runner.py)
- Détection statique de Java et inspection persistée. [project_detector.py](../src/testrepair/analysis/project_detector.py) · [inspection.py](../src/testrepair/analysis/inspection.py)
- Rattachement des traces Python aux fichiers du projet, observations JUnit et relecture des diagnostics. [source_context.py](../src/testrepair/analysis/source_context.py) · [failures.py](../src/testrepair/analysis/failures.py) · [diagnostic_service.py](../src/testrepair/analysis/diagnostic_service.py)
- Documentation des parcours existants. [README.md](../README.md) · [PROJECT_TEST_RUNS.md](PROJECT_TEST_RUNS.md) · [PROJECT_INSPECTION.md](PROJECT_INSPECTION.md) · [DATA_STORAGE.md](DATA_STORAGE.md) · [FAILURE_DIAGNOSIS.md](FAILURE_DIAGNOSIS.md) · [multi-language.md](multi-language.md)

Le champ `workspace` est ajouté au JSON du mode copie et réutilise le stockage existant sous `options.execution.workspace`. `Project.local_path` désigne toujours l’original. Les artefacts suivent le modèle existant. Le schéma SQLite et les tests historiques sont conservés.

## Utilisation

```powershell
$storage = "$env:LOCALAPPDATA\TestRepairAI"
testrepair run-project "C:\Projects\Python App" --workspace copy --persist --storage-dir $storage
testrepair run-project "C:\Projects\Java App" --workspace copy --build-tool gradle --timeout 120 --keep-workspace
testrepair history --storage-dir $storage
```

Les options d’exclusion, de conservation, d’interpréteur, de JDK et de sélection du build sont décrites avec les limites de la copie. [Guide complet](CONTROLLED_WORKSPACE.md)

## Résultats de validation

Suite complète lancée avec Python 3.13.2 et pytest 9.1.1. Les fournisseurs ont été désactivés hors des fixtures et les tests d’intégration IA ont utilisé leur transport simulé.

```powershell
.\.venv\Scripts\python.exe -B -m pytest -q -ra --tb=short -p no:cacheprovider
.\.venv\Scripts\python.exe -B -m testrepair.cli verify
```

| Vérification | Résultat | Portée |
|---|---|---|
| Suite complète | **353 collectés, 351 réussis, 0 échec, 0 erreur, 2 ignorés**, en 177,75 s | Les deux intégrations Maven historiques sont conditionnées à Maven sur le `PATH` de la suite. La distribution mise en cache a été sélectionnée séparément lors des essais natifs. |
| Tests ajoutés | **17 réussis** dans la suite complète | Cas Python, Git propre et sale, non-Git, copie et nettoyage, chemins avec espaces et caractères accentués, appels de build Java et XML. |
| Corpus historique | **12/12** sur `verify` | S01–S12 passent sur leur état de référence et reproduisent le résultat attendu sur leur version cible. |
| Python local | **Réussi** | Pytest réel depuis la copie, configurations INI et TOML, répertoires et conventions de collecte variés, sélection d’un nœud, venv non standard réutilisé, dépendance absente, zéro test, erreur, délai et interruption. La matrice native de cette session couvre Python 3.13.2. |
| Git et fichiers | **Réussi** | Comparaison des contenus, dates de modification et états Git avant et après sur des fixtures. Copies avec Git propre, Git sale et sans Git. Un modèle binaire ignoré, des données et les fichiers modifiés/non suivis ont été lus dans la copie. |
| Nettoyage | **Réussi sur les cas couverts** | Suppression après succès, échec, absence de tests, délai, interruption et erreur d’environnement. Conservation sur demande. Un verrou simulé produit `cleanup_failed`. Une jonction Windows est refusée puis exclue explicitement dans la fixture. |
| SQLite et rapport | **Réussi** | `show` relit depuis un autre processus les deux chemins, le rapport de diagnostic et les résultats après suppression de la copie. |
| Maven et Gradle simulés | **Réussi** | Lanceurs de fixture exécutés comme sous-processus. Contrôle du répertoire courant, des arguments hors ligne, du JDK choisi et du JUnit dans un chemin de rapport personnalisé. |
| Gradle natif | **Réussi** | Gradle 8.10.2, JDK 17.0.18 et JUnit 5 sur une fixture temporaire. Un vrai test réussi, XML récupéré depuis un emplacement personnalisé, copie supprimée et fichiers originaux identiques. |
| Maven natif | **Partiellement vérifié** | Maven 3.9.12 et JDK 17.0.18 hors ligne. La fixture vide renvoie `no_tests`. La fixture JUnit atteint Surefire, puis signale `environment_error / java_build_error` car `surefire-junit-platform:3.5.2` manque dans le cache. Les deux copies sont supprimées et les originaux restent identiques. Le passage de bout en bout d’un test JUnit sous Maven reste à vérifier avec un cache complet. |

Les essais JVM natifs ont utilisé des distributions et des dépendances déjà disponibles localement. Aucun téléchargement de dépendance n’a été nécessaire pour l’essai Gradle. [Tests ajoutés](../tests/integration/test_controlled_workspace.py) · [Tests Maven historiques](../tests/integration/test_multilanguage.py#L58)

## Sécurité et compatibilité restantes

La copie contient les écritures relatives habituelles et préserve le dépôt original dans les parcours testés. Elle partage les droits du compte courant. Un script peut accéder à des chemins absolus, au profil, aux ressources réseau ou aux caches du compte. Les installations Python en mode editable peuvent encore référencer l’original. Une copie partielle ou un nettoyage en échec sont signalés. Les modifications concurrentes de l’original ne forment pas un instantané atomique. L’arrêt des descendants détachés sous Windows reste une limite du contrôle de processus. [Limites détaillées](CONTROLLED_WORKSPACE.md#limites-de-sécurité)

## Évaluation mise à jour des jalons 0 à 5

Avec les 46 critères et le même poids par ligne que l’audit final, **34 critères sur 46 sont COMPLETE, soit 73,9 %**. L’évaluation du critère **3.04** passe à COMPLETE pour le parcours explicitement contrôlé et les projets de confiance. La ligne **3.08** passe de NOT IMPLEMENTED à PARTIALLY COMPLETE. La copie de l’état courant existe, tandis que l’exécution externe des deux révisions base/head manque. Les totaux deviennent 34 COMPLETE, 8 PARTIALLY COMPLETE, 2 NOT IMPLEMENTED et 2 NOT VERIFIED. Le Jalon 3 reste partiel. [Grille d’origine](MILESTONES_0_TO_5_FINAL_AUDIT.md#périmètre-et-calcul)

Restent ouverts dans le périmètre d’origine les contrats Pydantic, la décision sur la persistance systématique, l’exécution externe base/head, l’arrêt robuste des descendants, le collecteur d’exigences et la traçabilité des sources. Le Jalon 5 conserve ses écarts sur la preuve de gratuité et de connectivité, les reprises, le schéma natif et le modèle effectivement servi. La validation métier sur un dépôt externe réel distinct des fixtures et le test JUnit natif Maven attendent des conditions de validation appropriées. [Détail des écarts](MILESTONES_0_TO_5_FINAL_AUDIT.md#travail-restant-et-décision)

**Les projets `projet_ml_retail` et `SLRResearchAI-TD01` n’ont été ni exécutés ni modifiés.** Aucun fournisseur LLM réel n’a été appelé. Les essais ont utilisé uniquement des fixtures générées et le corpus interne autorisé.
