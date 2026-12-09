# TestRepair AI

Quand un test échoue après une modification du code, faut-il adapter le test ou corriger le programme ? TestRepair AI confronte les échecs pytest ou JUnit, le diff Git et les exigences métier de projets externes Python et Java. Il distingue un test obsolète (`test_obsolete`), une régression probable (`bug_probable`) ou un cas incertain (`uncertain`). Il propose un correctif ciblé lorsque les observations le justifient. S01–S12 servent de corpus de benchmark.

[Rapport final](docs/report/README.md) · [Résultats P1 avec Groq](results/ai/final-release-20261207/p1-synthesis.md) · [Description des scénarios](docs/scenarios.md)

## Tableau de bord local

Le tableau de bord suit les analyses en cours, affiche les preuves et les diffs, puis permet de revoir, appliquer en copie et valider les correctifs. Il retrouve les analyses et les artefacts dans le même stockage SQLite que la CLI. [Présentation et captures](docs/DASHBOARD.md) · [Démonstration](docs/USER_GUIDE.md#démonstration-du-tableau-de-bord) · [API](docs/API_REFERENCE.md)

Depuis la racine, après l’installation du venv, démarrer l’API dans un terminal PowerShell.

~~~powershell
.\.venv\Scripts\python.exe -m testrepair.api
~~~

Dans un second terminal ouvert à la racine, démarrer React.

~~~powershell
Set-Location frontend
npm.cmd ci
npm.cmd run dev
~~~

Ouvrir `http://127.0.0.1:5173`. Le diagnostic déterministe fonctionne sans clé. Groq Free est l’unique fournisseur proposé pour le diagnostic assisté. [Installation détaillée](docs/INSTALLATION.md) · [Configurer Groq](docs/LLM_PROVIDERS.md) · [Docker](docs/DOCKER.md)

[Validation v1.0.0](docs/MILESTONE_13_VALIDATION_REPORT.md) · [Captures et guide de présentation](docs/presentation/PRESENTATION_GUIDE.md) · [Changelog](CHANGELOG.md) · [Limites connues](docs/KNOWN_LIMITATIONS.md) · [Branches](docs/git-workflow.md)

## Démarrage rapide

Installez Python 3.11 ou supérieur depuis la racine du projet TestRepair. Git est facultatif et fournit le contexte historique lorsqu’il est disponible. Le diagnostic déterministe fonctionne hors ligne après l’installation. [Installation détaillée](docs/INSTALLATION.md)

### Windows avec PowerShell

```powershell
python -m venv .venv
$python = ".\.venv\Scripts\python.exe"
& $python -m pip install -r requirements.lock
& $python -m pip install --no-build-isolation --no-deps -e .
& $python -m pip check
& .\.venv\Scripts\testrepair.exe doctor
```

### Linux et macOS

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.lock
.venv/bin/python -m pip install --no-build-isolation --no-deps -e .
.venv/bin/python -m pip check
.venv/bin/testrepair doctor
```

Activez le venv avec `.\.venv\Scripts\Activate.ps1` sous PowerShell ou `source .venv/bin/activate` sous Bash et Zsh pour utiliser `testrepair` depuis un autre dossier. [Dépannage de la CLI](docs/TROUBLESHOOTING.md)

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

## Inspecter et tester un projet externe

`testrepair detect "C:\Projects\Mon projet Python"` affiche les métadonnées du projet. `inspect` y ajoute l’état Git et enregistre une analyse en attente que l’on peut retrouver avec `history` et `show`. [Détection, références Git et limitations](docs/PROJECT_INSPECTION.md)

`testrepair analyze "C:\Projects\Mon projet Python"` exécute pytest dans une copie et enregistre les résultats et le diagnostic. Exécutez uniquement des projets de confiance. Le code de test conserve les permissions du compte courant. Pour choisir le mode d’exécution et les options existantes, utilisez `run-project`. [Guide utilisateur](docs/USER_GUIDE.md) · [Workspace contrôlé](docs/CONTROLLED_WORKSPACE.md)

`testrepair diagnose <id-analyse>` peut relire une exécution et la comparer à une base avec `--base-analysis-id <id-base>`. `testrepair report <id-analyse>` affiche le rapport complet et `--output-dir <dossier>` écrit le bundle Markdown et JSON. [Diagnostic des échecs](docs/FAILURE_DIAGNOSIS.md)

Avec `--backend ai`, le diagnostic Python peut demander un avis à Groq Free. Il s’appuie sur les preuves locales si Groq est indisponible ou si sa réponse ne peut pas être validée. [Configurer Groq](docs/LLM_PROVIDERS.md)

### Réparer un projet Python avec revue

`patch generate` propose un changement ciblé depuis un diagnostic enregistré. `patch review` affiche le diff et ses garde-fous. Après `patch approve`, `patch apply` modifie la copie et `validate --trust-project` rejoue le test ciblé puis la suite complète. `patch export` restitue le diff vérifié. [Référence CLI](docs/CLI_REFERENCE.md) · [Sécurité](docs/SECURITY.md)

## Java avec Maven et Gradle

`testrepair analyze "<projet-java>" --build-tool maven` exécute JUnit dans une copie et enregistre les rapports et le diagnostic. Indique `--build-tool gradle` pour Gradle. Prépare le JDK et les dépendances du projet avant l’exécution. Les propositions Java prises en charge modifient un littéral relié à une exigence. Après revue et approbation, `validate --trust-project` vérifie la compilation, le test ciblé et la suite complète. [Adaptateur](docs/JAVA_ADAPTER.md) · [Diagnostic](docs/JAVA_DIAGNOSIS.md) · [Réparation](docs/JAVA_REPAIR.md) · [Validation](docs/JAVA_VALIDATION.md)

## Historique local

`testrepair history` liste les analyses par date avec les états d’exécution, de revue et de validation disponibles. Utilisez `--origin external` pour filtrer les projets externes. Les analyses du benchmark, par exemple celles produites par `testrepair run S01 --persist`, portent l’origine `benchmark`. `testrepair show <id>` affiche les données SQLite et les références d’artefacts. [Configuration du stockage](docs/DATA_STORAGE.md) · [Validation sur des projets externes](docs/MILESTONE_8_VALIDATION_REPORT.md)

## Architecture

- `scenarios/` regroupe les versions initiales et cibles, les exigences, les anciens tests et les fichiers modifiables pour S01 à S12.
- `src/testrepair/pipeline/` reproduit l’échec, prépare le contexte, valide le diff proposé et relance pytest après application aux tests autorisés.
- `src/testrepair/ai/` contient les prompts, le simulateur du benchmark et l’intégration Groq. Les anciens adaptateurs restent couverts par les tests de compatibilité.
- `contracts/` définit les échanges JSON. `evaluation/` et `handoff/partie-a/` fournissent les labels et références réservés à l’évaluation. [Architecture détaillée](docs/ARCHITECTURE.md) · [Contrats](contracts/README.md) · [Protocole d’évaluation](docs/evaluation-protocol.md)

## Campagne Groq

Le script PowerShell cible `openai/gpt-oss-20b` via Groq. Charger la clé de l’organisation Groq Free et définir `TESTREPAIR_GROQ_FREE_TIER_CONFIRMED=true` dans l’environnement de la session avant d’exécuter une campagne. L’option `-Plan` liste les essais prévus hors ligne.

```powershell
.\01-campagne-ia\Run-Campaign.ps1 -Plan
.\01-campagne-ia\Run-Campaign.ps1
.\02-revue-patches\Generate-Report.ps1 -Selection results/groq-v1/campaign-selection.json
```

Le script conserve la sélection et les traces dans `results/groq-v1/`. Après relecture, passer les verdicts à `Generate-Report.ps1` avec `-Reviews`. Les rapports de cette campagne sont écrits dans `reports/groq-v1/`. [Campagne](01-campagne-ia/README.md) · [Revue des patchs](02-revue-patches/README.md) · [Préparation du ZIP](03-cloture-github/README.md)

## Résultats

Sur les douze essais Groq retenus pour P1, la revue publiée confirme **6 réparations sur 6** pour les tests obsolètes. L’évaluation relève **0 fausse réparation sur 4 régressions**, **10 diagnostics corrects sur 10 cas déterminés** et **1 abstention appropriée sur 2 cas ambigus**. S12 reste non résolu après un succès technique. L’historique P2 comporte onze erreurs fournisseur sur douze essais, ce qui laisse la comparaison indéterminée. [Verdicts par scénario](results/ai/final-release-20261207/campaign_report.md) · [Campagne Groq historique](reports/ai/campaign_report.md)

Le dépôt publie les rapports, les verdicts et le manifeste de sélection. Le rejeu exact nécessite les douze dossiers d’exécution d’origine, à restaurer localement sous `results/ai/` en conservant les chemins du manifeste. [Manifeste de sélection](results/ai/final-release-20261207/selection.json) · [Procédure de reproduction](results/ai/final-release-20261207/p1-synthesis.md#reproduction-hors-ligne)
