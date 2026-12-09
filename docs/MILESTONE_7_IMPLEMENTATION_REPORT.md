# Jalon 7 — Réparation Python avec revue

**État final** — `COMPLETE`

Le parcours a été vérifié de bout en bout sur des projets Python temporaires indépendants. Une réparation de source et une mise à jour de test obsolète ont été proposées, approuvées explicitement, appliquées en copie et validées par pytest. Les cas `uncertain` et `environment_error` ont donné une abstention persistée.

## Architecture

1. Le runner pytest enregistre l’empreinte de la copie avant exécution et celle du fichier de test ou de source observé. Le générateur vérifie le diagnostic enregistré, l’exigence liée et le résultat individuel avant de préparer un diff limité à un fichier Python. Le mode CLI utilise le générateur déterministe. L’interface de proposition injectable réutilise `AIProvider`. [Générateur](../src/testrepair/repair/generator.py)
2. Le parseur de diffs existant vérifie les lignes d’origine. Les garde-fous contrôlent la syntaxe, la portée et les assertions et consignent les vérifications exécutées. Les propositions autorisées passent à `pending_review`. Les décisions d’approbation et de rejet sont datées et liées à l’empreinte du diff. [Garde-fous](../src/testrepair/repair/guardrails.py) · [Revue](../src/testrepair/repair/service.py)
3. L’application rematérialise le projet dans un workspace géré, contrôle son identité et ses empreintes, puis remplace le fichier ciblé par écritures atomiques au niveau du fichier. La copie appliquée et son empreinte sont conservées avec la référence au diff exact. [Application](../src/testrepair/repair/application.py)
4. La validation rejoue le test ciblé puis la suite complète dans deux copies séparées. Elle rattache les commandes, sorties et résultats à l’analyse et compare chaque résultat avec la référence. Les rapports Markdown et JSON sont produits à partir de SQLite et des artefacts vérifiés. [Validation](../src/testrepair/repair/validation.py) · [Rapports](../src/testrepair/repair/reporting.py)

## Fichiers et migration

- **Modules créés sous `src/testrepair/repair/`.** `__init__.py`, `generator.py`, `guardrails.py`, `service.py`, `application.py`, `validation.py`, `reporting.py` et `cli.py`.
- **Modules modifiés.** `src/testrepair/cli.py`. Dans `analysis/`, `diagnostic_inputs.py` et `pytest_evidence.py`. Dans `pipeline/`, `workspace.py`, `patch_guard.py`, `external_pytest_worker.py`, `external_runner.py`, `external_process.py` et `project_python.py`. Dans `persistence/`, `models.py` et `store.py`.
- **Migration créée.** `0003_repair_details.py` ajoute la colonne JSON `details` aux tables existantes `patches` et `validations`. Le test de montée depuis `0002` vérifie la conservation des anciens patchs, validations et artefacts. [Migration](../src/testrepair/persistence/migrations/versions/0003_repair_details.py) · [Test de migration](../tests/repair/test_persistence.py)
- **Tests créés.** `tests/repair/test_generation.py` ajoute 15 cas de génération et de garde-fous. `tests/repair/test_persistence.py` ajoute un cas de migration. `tests/integration/test_python_repair.py` ajoute 12 cas d’intégration.
- **Documentation créée.** `CLI_REFERENCE.md`, `SECURITY.md`, `TESTING.md` et ce rapport. **Documentation modifiée.** `README.md`, `docs/architecture.md`, `docs/FAILURE_DIAGNOSIS.md` et `docs/DATA_STORAGE.md`.

## Commandes et résultats

- La suite complète a été exécutée avant et après l’implémentation sous Python 3.13.2 avec `.\.venv\Scripts\python.exe -B -` et `pytest.main(["-q", "-ra", "-p", "no:cacheprovider"])`. Un hook bloquait les connexions et résolutions DNS dans le processus pytest. La dernière exécution utilisait aussi `--basetemp` dans un dossier temporaire dédié aux fixtures.
- **Avant** — 418 tests réussis et 2 ignorés en 218,06 secondes. **Après** — 446 tests réussis et 2 ignorés en 273,81 secondes. Les **28 nouveaux cas** réussissent. Les deux tests ignorés nécessitent Maven, absent de l’environnement.
- Les vérifications ciblées ont couvert le générateur et le parseur, les garde-fous, la revue et la migration, l’application, la validation pytest et les exports. Les commandes `python -B -m pytest` ont porté sur `tests/repair/`, `tests/pipeline/test_patch_guard.py`, `tests/persistence/test_analysis_store.py`, `tests/integration/test_python_diagnosis_engine.py` et `tests/integration/test_python_repair.py`.
- `.\.venv\Scripts\python.exe -B -m testrepair.cli verify --scenarios scenarios` a donné `ok` pour S01–S12. `run-all --scenarios scenarios --backend simulated --variant P1 --max-attempts 1 --results <dossier-temporaire>` a donné six cas `tests_passed` et six cas `no_patch`, avec un code de sortie 0. `git diff --exit-code -- scenarios` a confirmé l’intégrité du corpus suivi.
- Le test CLI a exécuté `run-project --workspace copy --diagnose`, `patch generate`, `patch review`, `patch export`, `patch approve`, `patch apply`, `validate --trust-project` et `report --repair` dans des processus séparés, depuis un autre répertoire. Les commandes et codes de sortie sont documentés. [Référence CLI](CLI_REFERENCE.md) · [Test du parcours CLI](../tests/integration/test_python_repair.py)

## Démonstrations et mesures sur fixtures

- **Réparation source.** L’exigence spécifiait `fees.rate() == 2` et l’implémentation renvoyait `1`. Le diagnostic a produit `bug_probable`. Le diff approuvé a changé le retour à `2` dans la copie. Le test ciblé et la suite complète ont réussi. La validation a pris **3,032 s**, et les empreintes du projet original concordent avant et après.
- **Test obsolète.** L’exigence est passée de `2` à `3` entre deux commits et le code respectait déjà la nouvelle valeur. Le patch a maintenu l’appel `rate()` et l’opérateur d’égalité en changeant la valeur attendue. Les deux étapes pytest ont réussi en **2,829 s** et le dépôt original est resté identique.
- **Régression détectée.** Un proposeur simulé a fourni un changement qui faisait réussir le test ciblé et échouer `test_regular`. Le rapport a enregistré une régression et une validation `failed` en **2,990 s**.
- **Autres états.** La démonstration CLI a validé en **2,948 s**. Avec une référence limitée à une sélection, les exécutions ciblée et complète ont réussi mais la conclusion est restée non concluante en **3,772 s**. Une copie altérée après application a donné `not_run` avant lancement de pytest.
- **Abstention et rejets.** Les deux fixtures `uncertain` et `environment_error` ont produit une raison persistée sans ligne de patch. Les dix propositions volontairement invalides ont été rejetées par les garde-fous. Le rejet humain a empêché toute application à sa proposition.

Ces durées proviennent des lignes `validations` de la suite finale. Parmi les cinq tentatives avec exécution complète sur ces fixtures, trois ont passé la validation, une a révélé une régression et une est restée non concluante. Ces compteurs décrivent les cas conçus pour cette validation. [Fixtures Python](../tests/integration/test_python_repair.py) · [Tests des garde-fous](../tests/repair/test_generation.py)

## Critères d’acceptation

1. **Critères 1 à 4 vérifiés.** Les diagnostics réels des fixtures produisent une proposition `source_patch` ou `test_patch` selon les preuves. `uncertain` et `environment_error` déclenchent une abstention persistée.
2. **Critères 5 à 7 vérifiés.** Les tests couvrent la syntaxe invalide, les chemins absolus et traversées, les fichiers protégés, les fichiers partagés, le contenu sensible, la portée et les assertions supprimées ou affaiblies. Une modification dont les effets restent incertains exige une revue.
3. **Critères 8 à 10 vérifiés.** Une proposition doit être approuvée explicitement. Un diff altéré, un projet changé et une copie altérée sont refusés aux étapes correspondantes. Les empreintes du projet original sont comparées après application et validation.
4. **Critères 11 à 13 vérifiés.** La CLI exécute le test ciblé et la suite complète dans deux copies. Une régression après réussite ciblée est détectée. Une référence partielle interdit une conclusion positive.
5. **Critères 14 à 16 vérifiés.** Revue, application et validation sont relues depuis SQLite dans un autre processus. Les rapports et le diff sont exportables. L’ancien rapport de diagnostic reste accessible par la CLI.
6. **Critères 17 à 20 vérifiés.** Les projets temporaires et S01–S12 couvrent les chemins d’exécution. La suite complète est sans nouvel échec. Les guides décrivent les limites et toutes les étapes du parcours. [Guide CLI](CLI_REFERENCE.md) · [Sécurité](SECURITY.md) · [Stockage](DATA_STORAGE.md) · [Tests](TESTING.md)

## Limites

Le générateur déterministe traite les changements littéraux étayés. Une modification de source plus complexe demande un proposeur injectable et une preuve suffisante. Une exécution historique sans les empreintes introduites par ce jalon exige une nouvelle exécution en copie pour produire un patch. Une comparaison concluante suppose une référence complète et des identifiants de tests et versions Python et pytest comparables.

La validation du jalon utilise des copies et des projets de confiance. Docker Desktop était installé, mais son service local était indisponible. Le profil enfant temporaire filtre l’environnement et le processus conserve les permissions du compte. Les accès absolus et réseau restent possibles. Les fournisseurs ont été simulés pendant la validation et le parcours déterministe fonctionne sans clé API. [Limites de sécurité](SECURITY.md)
