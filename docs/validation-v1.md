# Rapport de validation de TestRepair AI 1.0

**7 décembre 2026** · Branche `integration-parties-a-b` · Base avant la mission `f53f510`

## Audit du ZIP et du dépôt

La comparaison a porté sur 207 fichiers de travail et 211 fichiers de projet dans le ZIP de référence. Parmi les 207 fichiers locaux, 195 étaient identiques octet pour octet et 12 avaient un contenu différent. Le ZIP proposait quatre fichiers de tests supplémentaires. Les 443 fichiers de preuves expérimentales étaient identiques. Les 347 fichiers du `.git` du ZIP ont été écartés de la comparaison fonctionnelle. L’historique du dépôt de travail a servi de base.

Les différences portent sur le fournisseur, le parseur, le service, P1 et P2, le garde-fou, le runner, les contrats et la documentation. Les labels, exigences, instantanés et tests initiaux des 12 scénarios concordaient. Les tests supplémentaires du ZIP ont servi à identifier les cas à couvrir dans la suite du dépôt.

| Défaut ou écart constaté | Correction appliquée |
|---|---|
| Le fournisseur avait un seul repli Groq vers `json_object`, aucune gestion de `Retry-After` et pouvait relancer un échec permanent au niveau du pipeline. | Négociation bornée selon le motif du HTTP 400, prise en charge de `Retry-After` en secondes ou sous forme de date HTTP et arrêt des tentatives sans issue. |
| Une génération refusée ou tronquée pouvait être mal classée. Le ZIP proposait d’accepter certains HTTP 400 via `failed_generation`. | Le statut HTTP reste visible. Le contenu refusé est conservé comme preuve expurgée. Seule une réponse reçue après succès HTTP peut produire une proposition. |
| Le parseur rejetait les enveloppes Markdown courantes et acceptait certains contenus mal typés. Le ZIP transformait un patch vide en `null`. | Le parseur accepte une enveloppe unique autour d’un objet complet, rejette les doublons et vérifie le contrat strictement sans conversion implicite. |
| La forme positionnelle historique d’`AIService` pouvait annoncer `analyzed` après une erreur. | Le service conserve le statut d’erreur et transmet le motif et les informations utiles au runner. |
| Les prompts répétaient les règles et expliquaient peu l’encodage du diff dans JSON. | P1 et P2 précisent l’échappement et le contexte exact, avec un exemple extérieur aux scénarios. |
| Les hunks sans contexte ou mal positionnés étaient rejetés même quand leur emplacement était déterminable. Le ZIP proposait aussi d’ignorer certains compteurs erronés. | Reconstruction à partir d’un emplacement exact et unique en cas de correction du positionnement. Les compteurs restent contrôlés. Le diff proposé et le diff appliqué ont chacun leur preuve. |
| Après un rejet AST, le garde-fou pouvait avoir déjà modifié sa copie de travail. Une assertion pouvait changer d’opérateur. | Contrôle des changements avant écriture, application exacte vérifiée, restauration si nécessaire et protection de la structure des assertions, de la collecte et des tests sautés. |
| Le script de campagne pouvait copier des essais d’autres dossiers ou relire des erreurs fournisseur comme des cas terminés. Les rapports pouvaient compter des reprises et des copies. | Campagne à configuration fixe, reprise à partir d’une sélection par scénario et variante et métriques recalculées depuis les verdicts. |
| Le README reçu portait surtout sur une correction. Les scripts de clôture poussaient la branche ou le tag. | README du projet, commandes locales de validation et d’archivage et commandes de publication à exécuter sur autorisation. |

## Validation locale exécutée

| Contrôle | Résultat |
|---|---|
| Suite pytest complète | **134 tests réussis**, dont provider, parseur, prompts, garde-fou, évaluation, intégration et scénarios |
| Commande `testrepair verify` issue de l’installation 1.0.0 | **12 scénarios vérifiés**. Les anciens tests passent sur les 12 instantanés initiaux. Les 12 cibles reproduisent l’échec attendu, dont deux erreurs de collecte pour S04 et S05. |
| Références indépendantes | **12 cas réussis** dans la suite. Les six réparations repassent sur la cible. Les contrôles indépendants détectent S07 à S10 sur la cible. S11 et S12 vérifient une abstention motivée sans patch. |
| Remise A | S01, S02 et S03 validés avec les diffs de référence. Les défauts S07 et S08 sont reproduits. Le changement qui masquerait S07 est rejeté. L’abstention S11 est documentée. |
| P1 et P2 déterministes | Par variante, **6** `test_obsolete` avec `tests_passed`, **4** `bug_probable` avec `no_patch` et **2** `incertain` avec `no_patch`. |
| Compilation et syntaxe | **107** fichiers Python de projet compilés, schémas JSON lus et **5** scripts PowerShell analysés. |
| Installation | Paquet TestRepair AI 1.0.0 installé localement en mode éditable. Les commandes et les prompts se chargent. |

Validation sur Windows avec Python 3.11.3, pytest 9.1.1 et Git 2.47.1. Le lanceur de l’environnement `.venv` existant pointait vers un Python Windows Store inaccessible au processus. La validation a utilisé un environnement Python 3.11 distinct dans `results/.validation/env311`, et un dossier temporaire propre pour pytest.

| Scénarios | Attente des labels | Résultat déterministe de chaque variante |
|---|---|---|
| S01 à S06 | `test_obsolete` | `tests_passed` |
| S07 à S10 | `bug_probable` | `no_patch` |
| S11 et S12 | `incertain` | `no_patch` |

## S04 et campagne Groq

Trois essais historiques S04 P1 ont reçu un HTTP 400 lié à la validation du JSON. L’essai S04 P2 archivé a reçu un HTTP 429. Un autre essai S04 P1 a produit le changement d’import attendu sans contexte, puis a été rejeté par l’ancien pipeline. Ce diff archivé a été rejoué sur une copie avec le garde-fou corrigé. Le diff reconstruit change seulement l’import et les deux tests S04 réussissent. L’enregistrement d’origine conserve son statut `patch_rejected`.

La campagne réelle sur cette version est en attente. L’environnement de validation ne disposait ni de `GROQ_API_KEY` ni de `TESTREPAIR_API_KEY`. La confirmation de S04 sur Groq exige une nouvelle réponse du modèle. Le plan des 24 cas a été vérifié et S04 peut être lancé seul avant la reprise complète. [Procédure Groq](../01-campagne-ia/README.md)

## Résultats Groq historiques

La sélection prend un seul résultat de `openai/gpt-oss-20b` pour chaque couple scénario et variante dans les dossiers historiques P1 et P2. Les essais de dépannage dispersés et le résultat S01 d’un autre modèle sont écartés de cette sélection. Le succès S03 retrouvé dans un dossier de dépannage P1 est préservé à son emplacement. Les trois réparations avec tests réussis ont été rejouées et comparées aux références. [Sélection](../evaluation/historical-groq-selection.json) · [Revue](../02-revue-patches/reviews-historical-groq.csv)

| Résultat ou mesure | P1 | P2 |
|---|---:|---:|
| Exécutions vues | 12 | 12 |
| `tests_passed` | 2 | 1 |
| `patch_rejected` | 2 | 0 |
| `provider_error` | 8 | 11 |
| Diagnostic correct sur l’ensemble des labels | 4/12 | 1/12 |
| M3, diagnostic correct sur les cas déterminés | 4/10 | 1/10 |
| M1, réparation correcte sur les tests obsolètes | 2/6 | 1/6 |
| Taux de rejet sur les propositions | 2/4 | 0/1 |
| Taux de réussite après patch appliqué | 2/2 | 1/1 |
| Durée moyenne d’exécution | 1,861 s | 1,594 s |
| Total de tokens déclarés | 14 203 | 4 053 |
| Coût communiqué | N/A | N/A |

Le F1 `test_obsolete` est de 80,00 % pour P1 et de 28,57 % pour P2. Les deux variantes ont une précision de 100 % sur cette classe parmi les diagnostics émis, avec des rappels de 66,67 % et 16,67 %. Les erreurs fournisseur empêchent une comparaison fiable de la performance des prompts à partir de cet historique. Les mesures, dénominateurs et statuts par scénario sont fournis dans les exports. [Rapport](../reports/ai/campaign_report.md) · [CSV](../reports/ai/campaign_metrics.csv) · [JSON](../reports/ai/campaign_report.json)

## Reproduction en PowerShell

Depuis la racine, utiliser le Python de l’environnement installé. Les deux dossiers de démonstration peuvent être changés à chaque répétition.

```powershell
$python = ".\.venv\Scripts\python.exe"
& $python -m pytest -q
& $python -m testrepair.cli verify
& $python -m compileall -q src contracts evaluation scenarios sut tests handoff examples 03-cloture-github
& $python handoff/partie-a/verify.py
& $python -m testrepair.cli run-all --variant P1 --results results/demo-v1/P1 --max-attempts 1
& $python -m testrepair.cli run-all --variant P2 --results results/demo-v1/P2 --max-attempts 1
.\02-revue-patches\Convert-Reviews.ps1 -InputCsv 02-revue-patches/reviews-historical-groq.csv -ResultsRoot results/ai -Selection evaluation/historical-groq-selection.json -OutputJson results/historical-groq-reviews.json
.\02-revue-patches\Generate-Report.ps1 -ResultsRoot results/ai -Selection evaluation/historical-groq-selection.json -Reviews results/historical-groq-reviews.json -Output reports/ai
.\01-campagne-ia\Run-Campaign.ps1 -Plan
.\03-cloture-github\Finalize-v1.ps1
```

La reprise Groq, la revue de ses nouveaux diffs et la validation des métriques de cette nouvelle campagne restent nécessaires avant publication. Les commandes Git de clôture figurent dans le guide. [Préparation Git](../03-cloture-github/README.md)

## Fichiers de cette livraison

59 fichiers. A signifie ajouté et M modifié.

| État | Fichier |
|---|---|
| M | `.gitignore` |
| A | `01-campagne-ia/README.md` |
| A | `01-campagne-ia/Run-Campaign.ps1` |
| A | `02-revue-patches/Convert-Reviews.ps1` |
| A | `02-revue-patches/Generate-Report.ps1` |
| A | `02-revue-patches/README.md` |
| A | `02-revue-patches/reviews-historical-groq.csv` |
| A | `02-revue-patches/reviews_template.csv` |
| A | `03-cloture-github/Finalize-v1.ps1` |
| A | `03-cloture-github/Prepare-PR.ps1` |
| A | `03-cloture-github/README.md` |
| A | `03-cloture-github/build_archive.py` |
| A | `CORRECTIONS-ET-VALIDATION.md` |
| M | `README.md` |
| M | `contracts/models.py` |
| M | `contracts/repair-proposal.schema.json` |
| M | `contracts/run-result.schema.json` |
| M | `docs/campaign-metrics.md` |
| M | `docs/installation.md` |
| M | `docs/patch-safety.md` |
| A | `docs/validation-v1.md` |
| A | `evaluation/historical-groq-selection.json` |
| A | `evaluation/reference_tests/test_s04.py` |
| A | `evaluation/reference_tests/test_s05.py` |
| A | `evaluation/reference_tests/test_s06.py` |
| A | `evaluation/reference_tests/test_s09.py` |
| A | `evaluation/reference_tests/test_s10.py` |
| M | `handoff/partie-a/README.md` |
| M | `handoff/partie-a/verify.py` |
| M | `pyproject.toml` |
| A | `reports/ai/campaign_metrics.csv` |
| A | `reports/ai/campaign_report.json` |
| A | `reports/ai/campaign_report.md` |
| A | `requirements.txt` |
| M | `src/testrepair/ai/patch_validator.py` |
| M | `src/testrepair/ai/prompt_builder.py` |
| M | `src/testrepair/ai/prompts/p1.txt` |
| M | `src/testrepair/ai/prompts/p2.txt` |
| M | `src/testrepair/ai/provider.py` |
| M | `src/testrepair/ai/real_provider.py` |
| M | `src/testrepair/ai/response_parser.py` |
| M | `src/testrepair/ai/service.py` |
| M | `src/testrepair/contracts/models.py` |
| M | `src/testrepair/evaluation/evaluate.py` |
| M | `src/testrepair/evaluation/metrics_campaign.py` |
| M | `src/testrepair/evaluation/report_cli.py` |
| M | `src/testrepair/evaluation/reporting.py` |
| M | `src/testrepair/pipeline/git_diff.py` |
| M | `src/testrepair/pipeline/patch_guard.py` |
| M | `src/testrepair/pipeline/pytest_runner.py` |
| M | `src/testrepair/pipeline/pytest_worker.py` |
| M | `src/testrepair/pipeline/runner.py` |
| M | `src/testrepair/pipeline/workspace.py` |
| M | `tests/ai/test_prompts.py` |
| M | `tests/ai/test_provider.py` |
| M | `tests/ai/test_response_parser.py` |
| M | `tests/integration/test_combined_project.py` |
| M | `tests/pipeline/test_patch_guard.py` |
| A | `tests/scenarios/test_reference_validation.py` |
