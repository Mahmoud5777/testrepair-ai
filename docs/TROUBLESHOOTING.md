# Dépanner la CLI Python

## PowerShell ne reconnaît pas testrepair

Depuis la racine de TestRepair AI, lance `.\.venv\Scripts\testrepair.exe --help` ou active le venv avec `.\.venv\Scripts\Activate.ps1`. Si l’exécutable manque, installe le paquet avec `.\.venv\Scripts\python.exe -m pip install --no-build-isolation --no-deps -e .` après l’installation du lock. Si le poste restreint l’exécution de scripts PowerShell, utilise directement l’exécutable ou `.\.venv\Scripts\python.exe -m testrepair.cli`. [Installation](INSTALLATION.md)

## Choose a results directory outside the inspected project

Place le stockage et les résultats hors du projet cible et hors de la racine de son dépôt Git. Avec le mode copie, le dossier `results` par défaut est sous le stockage. Si un emplacement configuré se trouve dans le projet, sélectionne un nouveau chemin absolu.

```powershell
$storage = Join-Path $env:LOCALAPPDATA 'TestRepairAI'
$results = Join-Path $storage 'results'
testrepair analyze "C:\Projects\Mon projet Python" --storage-dir $storage --results $results
```

## Pytest manque, ne collecte aucun test ou signale une dépendance introuvable

Consulte `doctor`, puis vérifie dans le JSON de l’analyse l’interpréteur choisi et l’erreur enregistrée. Utilise `--python <chemin-vers-python>` pour sélectionner le venv préparé du projet. Vérifie ses dépendances, le répertoire transmis à `detect`, la configuration pytest et l’éventuel filtre `--test-path`. Une erreur d’environnement peut entraîner une abstention. [Exécution pytest](PROJECT_TEST_RUNS.md)

## Le correctif est refusé, obsolète ou non concluant

Lis la décision et les preuves avec `report <id-analyse>`. Une abstention signale une information manquante ou un cas hors de portée du remplacement littéral. Pour un diff proposé, lis `patch review` puis enregistre ton approbation ou ton rejet. Si l’état examiné a changé, relance `analyze` et génère une nouvelle proposition. En cas de validation non concluante, vérifie la sélection initiale et la section des régressions dans le rapport. [Référence CLI](CLI_REFERENCE.md)

## Une analyse ou un artefact est introuvable

Réutilise le même `--storage-dir` et contrôle l’identifiant avec `history --json`. `doctor` vérifie la lecture de SQLite. Le rapport indique quels artefacts sont absents, illisibles ou altérés. Pour récupérer un ancien diff, restaure l’artefact vérifié depuis ta sauvegarde avec les données SQLite correspondantes, ou crée une nouvelle analyse si le projet est encore disponible. Sélectionne un dossier neuf pour réexporter le bundle. [Stockage](DATA_STORAGE.md)

## Un fournisseur IA ou Docker apparaît indisponible

Le diagnostic déterministe et le générateur local fonctionnent sans clé ni Docker. `doctor` vérifie la configuration des fournisseurs et la réponse éventuelle d’un daemon Docker local. Un statut fournisseur `OK` avec `connectivity: not_checked` confirme uniquement la configuration locale. [Fournisseurs](LLM_PROVIDERS.md) · [Sécurité](SECURITY.md)

## Le test dure trop longtemps

Utilise `Ctrl+C` dans le terminal de la commande active. Pour les prochains lancements, `--timeout` fixe le délai pytest sur `analyze`, `run-project` et `validate`. Exporte le rapport de l’exécution persistée pour consulter le statut disponible.
