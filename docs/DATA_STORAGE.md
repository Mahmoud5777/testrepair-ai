# Historique SQLite

Le stockage contient une base `testrepair.db` et les fichiers sous `artifacts/<id-analyse>/`. Chaque analyse reçoit un identifiant UUID. Alembic applique les migrations embarquées à l’ouverture du stockage. Les traces historiques de campagne continuent à être écrites à l’emplacement passé à `--results`.

## Configuration

Installer les dépendances du projet comme indiqué dans le guide d’installation. Les commandes de persistance utilisent `--storage-dir` en priorité, puis `TESTREPAIR_STORAGE_DIR`, puis le chemin utilisateur enregistré dans Paramètres, puis `~/.testrepair-ai`. Pour réutiliser le même stockage depuis plusieurs répertoires de travail, configurer un chemin absolu. [Installation locale](INSTALLATION.md)

## Enregistrer et relire une analyse

Depuis le dépôt, activer l’environnement virtuel et lancer le benchmark Python. Cet exemple utilise le fournisseur simulé déclaré et des exécutions pytest réelles.

```powershell
$env:TESTREPAIR_STORAGE_DIR = "$env:LOCALAPPDATA\TestRepairAI"
testrepair run S01 --persist --max-attempts 1 --results results/demo-s01-history
```

Une fois la commande terminée, la relecture peut s’effectuer dans une nouvelle session PowerShell, depuis n’importe quel dossier. Réactiver le même environnement virtuel ou utiliser la CLI installée.

```powershell
testrepair history --storage-dir "$env:LOCALAPPDATA\TestRepairAI"
testrepair show <id-analyse> --storage-dir "$env:LOCALAPPDATA\TestRepairAI"
```

Remplacer `<id-analyse>` par l’identifiant indiqué par `history`. `history --json` expose la liste en JSON et `--limit N` limite le nombre d’analyses affichées. `show` renvoie une analyse complète en JSON. Les chemins d’artefacts sont relatifs au répertoire de stockage.

Avec `--persist` ou un `--storage-dir` explicite, `run` et `run-all` enregistrent une analyse par scénario Python exécuté. L’exécution de référence porte la phase `base`, chaque tentative sur la version cible la phase `head` et chaque relance après application la phase `validation`. `verify --persist` enregistre `base` et `head`. Une validation existe lorsqu’une relance a eu lieu.

L’origine `benchmark` identifie les analyses du corpus. Les diagnostics du fournisseur simulé portent la méthode `simulated`. Avec le client HTTP existant, SQLite conserve le nom du fournisseur, le modèle et les métadonnées des appels effectivement tentés. `inspect` utilise le même stockage pour les projets Python et Java externes et enregistre leur préparation avec le statut `pending`, en amont de l’exécution des tests. [Inspection des projets externes](PROJECT_INSPECTION.md)

`run-project --persist` crée une nouvelle analyse `external` et enregistre la tentative pytest ou JUnit en phase `head`. `show` fournit les résultats par test, les liens vers les artefacts et le résumé sous `options.execution`. Dans le mode copie, `project.local_path` reste le chemin original et `options.execution.workspace` décrit la copie et son nettoyage. `summary <répertoire-des-résultats>` lit les exports du benchmark et du runner externe. [Workspace contrôlé](CONTROLLED_WORKSPACE.md)

La migration `0002` ajoute les rapports de causes racines. Un rapport appartient à une exécution précise. `show` les expose sous `failure_reports` et `report --analysis-id` relit le rapport de l’exécution sélectionnée. Les diagnostics historiques de campagne restent sous `diagnoses`. [Diagnostic et relecture](FAILURE_DIAGNOSIS.md)

La migration `0003` ajoute `details` aux lignes `patches` et `validations`. Une proposition externe conserve l’identifiant du diagnostic, ses preuves, le diff, les empreintes avant et après, les garde-fous et les décisions de revue. Une validation relie les exécutions ciblée et complète, leurs commandes, leurs sorties et leur comparaison. Une abstention ou un rejet par les garde-fous avant proposition est enregistré dans un artefact `repair-decision.json`.

La copie appliquée reste sous `repairs/<patch-id>/workspace` dans le stockage. Le rapport historique est indépendant de cette copie. Si la copie a été déplacée, altérée ou supprimée, la validation la refuse. Le dossier des copies conservées a un cycle de vie distinct des artefacts d’analyse. [Relecture et exports](CLI_REFERENCE.md)

## Format et cycle de vie

- `AnalysisStore` fournit `create_analysis`, `history`, `get_analysis`, `update_analysis` et `delete_analysis`. Il enregistre séparément les exécutions, leurs résultats par test, les diagnostics et leurs preuves, les appels LLM, les patchs et les validations. La source d’origine peut être déplacée après l’analyse.
- Les rapports JSON, sorties des tests, rapports JUnit et diffs sont enregistrés en tant qu’artefacts textuels. SQLite relie leurs chemins, types, tailles et empreintes SHA-256 aux analyses ou aux exécutions correspondantes.
- La suppression par `delete_analysis` retire les enregistrements dépendants puis les artefacts gérés. Le même identifiant permet de retenter le nettoyage si un fichier est verrouillé. Les traces de campagne héritées sous `--results` ont leur propre cycle de vie.
- Les clés configurées et les identifiants reconnaissables sont masqués avant écriture. Les métadonnées d’appel décrivent les tentatives, le statut HTTP, la durée et les compteurs disponibles.
- La lecture restitue les étapes déjà enregistrées après une interruption. En cas d’arrêt forcé pendant une analyse, l’état `running` peut rester visible jusqu’à sa mise à jour. [Implémentation du stockage](../src/testrepair/persistence/store.py) · [Migration initiale](../src/testrepair/persistence/migrations/versions/0001_initial_analysis_storage.py)
