# TestRepair AI

Quand un test échoue après une modification du code, faut-il adapter le test ou corriger le programme ? TestRepair AI confronte l’échec pytest, le diff Git et les exigences métier. Il propose une adaptation pour un test obsolète (`test_obsolete`), signale une régression probable (`bug_probable`) ou précise l’information manquante (`incertain`). Le prototype a été évalué sur douze scénarios d’une bibliothèque Python.

[Rapport final](docs/report/README.md) · [Résultats P1 avec Groq](results/ai/final-release-20261207/p1-synthesis.md) · [Description des scénarios](docs/scenarios.md)

## Démarrage rapide

Installer Python 3.11 ou supérieur et Git. Exécuter les commandes depuis la racine du dépôt. Le premier essai utilise le fournisseur simulé et fonctionne hors ligne.

### Windows avec PowerShell

```powershell
python -m venv .venv
$python = ".\.venv\Scripts\python.exe"
& $python -m pip install -r requirements.txt
& $python -m pip install --no-build-isolation --no-deps -e .
& $python -m testrepair.cli run S01 --results results/demo-s01
```

### Linux et macOS

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m pip install --no-build-isolation --no-deps -e .
.venv/bin/testrepair run S01 --results results/demo-s01
```

S01 doit afficher `test_obsolete` et `tests_passed`. Le chemin affiché pointe vers `result.json`. Le dossier `attempt-1/` contient l’analyse, le diff proposé, le diff appliqué et les sorties de pytest. [Installation et lecture des traces](docs/installation.md)

## Validation et démonstration

Avec le Python de l’environnement virtuel, lancer la suite du projet, la vérification des douze scénarios sur leurs deux versions et les références de la partie A. Exemple PowerShell.

```powershell
& $python -m pytest -q
& $python -m testrepair.cli verify
& $python handoff/partie-a/verify.py
```

En environnement virtuel activé, la commande `testrepair` permet aussi de parcourir le corpus complet. Utiliser un nouveau dossier de résultats pour chaque répétition.

```powershell
testrepair run-all --variant P1 --results results/demo-v1/P1 --max-attempts 1
testrepair run-all --variant P2 --results results/demo-v1/P2 --max-attempts 1
testrepair report --results results/demo-v1 --labels evaluation/labels.json --output reports/demo-v1
```

## Architecture

- `scenarios/` regroupe les versions initiales et cibles, les exigences, les anciens tests et les fichiers modifiables pour S01 à S12.
- `src/testrepair/pipeline/` reproduit l’échec, prépare le contexte, valide le diff proposé et relance pytest après application aux tests autorisés.
- `src/testrepair/ai/` contient les prompts P1 et P2, le fournisseur simulé et le client compatible avec l’API Chat Completions. P2 explicite les étapes de vérification des exigences, des assertions et de l’abstention.
- `contracts/` définit les échanges JSON. `evaluation/` et `handoff/partie-a/` fournissent les labels et références réservés à l’évaluation. [Architecture détaillée](docs/architecture.md) · [Contrats](contracts/README.md) · [Protocole d’évaluation](docs/evaluation-protocol.md)

## Campagne Groq

Le script PowerShell cible `openai/gpt-oss-20b` via Groq. Charger `GROQ_API_KEY` dans l’environnement de la session avant d’exécuter une campagne. L’option `-Plan` liste les essais prévus hors ligne.

```powershell
.\01-campagne-ia\Run-Campaign.ps1 -Plan
.\01-campagne-ia\Run-Campaign.ps1
.\02-revue-patches\Generate-Report.ps1 -Selection results/groq-v1/campaign-selection.json
```

Le script conserve la sélection et les traces dans `results/groq-v1/`. Après relecture, passer les verdicts à `Generate-Report.ps1` avec `-Reviews`. Les rapports de cette campagne sont écrits dans `reports/groq-v1/`. [Campagne](01-campagne-ia/README.md) · [Revue des patchs](02-revue-patches/README.md) · [Préparation du ZIP](03-cloture-github/README.md)

## Résultats

Sur les douze essais Groq retenus pour P1, la revue publiée confirme **6 réparations sur 6** pour les tests obsolètes. L’évaluation relève **0 fausse réparation sur 4 régressions**, **10 diagnostics corrects sur 10 cas déterminés** et **1 abstention appropriée sur 2 cas ambigus**. S12 reste non résolu après un succès technique. L’historique P2 comporte onze erreurs fournisseur sur douze essais, ce qui laisse la comparaison indéterminée. [Verdicts par scénario](results/ai/final-release-20261207/campaign_report.md) · [Campagne Groq historique](reports/ai/campaign_report.md)

Le dépôt publie les rapports, les verdicts et le manifeste de sélection. Le rejeu exact nécessite les douze dossiers d’exécution d’origine, à restaurer localement sous `results/ai/` en conservant les chemins du manifeste. [Manifeste de sélection](results/ai/final-release-20261207/selection.json) · [Procédure de reproduction](results/ai/final-release-20261207/p1-synthesis.md#reproduction-hors-ligne)
