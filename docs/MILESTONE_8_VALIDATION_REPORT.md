# Jalon 8 — Validation de la CLI Python

## Audit initial

Le dépôt était sur `chore/hygiene` au commit `c475837`, avec les changements locaux des jalons précédents. La suite de référence hors ligne a donné **446 réussites et 2 tests ignorés en 333,66 s**. Les deux exclusions nécessitaient Maven. Le lanceur Python utilisait `pytest.main(["-q", "-ra", "-p", "no:cacheprovider"])` et bloquait les connexions réseau dans le processus de test.

- `detect` et `inspect` couvrent la détection et Git. `run-project` lance pytest et peut enregistrer le diagnostic. `diagnose` et `show` relisent les analyses. `run`, `run-all`, `verify`, `summary` et la variante campagne de `report` servent au corpus.
- `patch generate/show/review/approve/reject/export/apply`, `validate` et `report --repair` couvrent le parcours avec revue. Les garde-fous et la validation pytest du Jalon 7 sont réutilisables. [Rapport du Jalon 7](MILESTONE_7_IMPLEMENTATION_REPORT.md)
- `doctor` et `analyze` sont absents. L’annulation d’une commande synchrone se fait depuis le terminal. Le projet possède déjà la gestion de l’interruption et des délais.
- `history` affiche l’identité et le statut de l’analyse. Le résultat d’exécution, la catégorie, la revue et la validation demandent une consultation séparée. Le rapport de réparation échoue si un artefact référencé est introuvable ou illisible. Le rapport de diagnostic accepte `--analysis-id` et le parcours utilisateur complet manque de documentation consolidée.
- Docker Desktop est installé et le service Linux local est indisponible. Les copies exécutent avec les permissions du compte, et les fournisseurs n’ont pas été connectés pour l’audit. [Sécurité](SECURITY.md)

L’implémentation ajoute les commandes manquantes, enrichit la consultation SQLite et traite les artefacts indisponibles dans les rapports. Elle réutilise le runner, le diagnostic, l’approbation et l’export exact du diff.

## Commandes livrées

- `doctor [chemin] [--json] [--storage-dir <dossier>]` vérifie l’installation et les dépendances, lit SQLite sans appliquer de migration, inspecte les marqueurs du projet et indique la configuration locale des fournisseurs. La sonde Docker se limite aux sockets locaux. [Contrôles](../src/testrepair/doctor.py)
- `analyze <chemin> [--python <interpréteur>] [--storage-dir <dossier>]` lance pytest en copie et sauvegarde le contexte, les résultats et le diagnostic. Les codes pytest disponibles sont préservés. [Entrées CLI](../src/testrepair/cli.py)
- `history [--project <texte>] [--status <état>] [--origin <origine>] [--order newest|oldest] [--limit N] [--offset N] [--json]` relit les états du test, du diagnostic, de la revue, de l’application et de la validation. [Requêtes SQLite](../src/testrepair/persistence/store.py)
- `report <id-analyse> [--execution-id N] [--patch-id N] [--format json|markdown] [--output-dir <dossier>]` relit les données et exporte un bundle. L’état des artefacts fait partie du rapport. Les anciennes entrées `report --analysis-id`, `report --repair` et `report --results ... --labels ...` restent disponibles. [Rendus et exports](../src/testrepair/repair/reporting.py)
- `patch export <id-patch> [--output <fichier>]` a été vérifié avec comparaison des octets et contrôle du chemin. La commande lit le diff persistant et l’application demeure une action distincte. [CLI de réparation](../src/testrepair/repair/cli.py)

La CLI conserve `detect`, `inspect`, `run-project`, `diagnose`, `show`, les autres sous-commandes `patch`, `validate` et les commandes de benchmark `run`, `run-all`, `verify` et `summary`. L’annulation synchrone passe par `Ctrl+C`. [Référence CLI](CLI_REFERENCE.md)

## Installation vérifiée

La validation du 9 décembre 2026 a utilisé Windows, **TestRepair AI 1.0.0, Python 3.13.2, pytest 9.1.1, SQLite 3.45.3** et Git 2.47.0.windows.1. Un venv neuf a été créé dans un dossier avec espaces. Depuis la racine de TestRepair, les dépendances verrouillées et le paquet éditable ont été installés sans index à partir d’un wheelhouse préparé pour cette plateforme.

```powershell
python -m venv $venv
$python = Join-Path $venv 'Scripts\python.exe'
$cli = Join-Path $venv 'Scripts\testrepair.exe'
& $python -m pip install --no-index --find-links $wheelhouse -r requirements.lock
& $python -m pip install --no-index --no-build-isolation --no-deps -e .
& $python -m pip check
& $cli --help
& $cli doctor --json
```

`pip check` a renvoyé `No broken requirements found.` Avec le stockage d’`atomicwrites`, `doctor` a validé la révision SQLite `0003`, l’accès aux artefacts et la détection de pytest. Le répertoire de résultats par défaut était absent car l’exécution utilisait un `--results` distinct. Les fournisseurs étaient désactivés pour cet essai, avec `connectivity: not_checked`. Docker Desktop était présent et son daemon local indisponible. `container_execution_available` valait `false`. [Installation](INSTALLATION.md)

## Validation sur deux dépôts indépendants

Les deux révisions MIT ci-dessous ont fait l’objet d’une décision de confiance pour cette validation. Les fichiers collectés par pytest et le code importé ont été examinés avant exécution. La vérification a utilisé des copies contrôlées et un venv contenant pytest et les dépendances verrouillées de TestRepair. Les sorties et les bases SQLite étaient hors des clones. Les deux analyses ont utilisé le backend déterministe.

- **atomicwrites 1.4.1**, commit `e05d8c985a10176ad43eefb9c4bfa6d7ab176719`, analyse `c244e5f0aabf4e0caf8f890158abc0b0`. Pytest a collecté et réussi **6 tests**, sans échec, erreur ni saut. `analyze` a renvoyé `0` et le diagnostic est `no_failures`. Les motifs `README.rst` et `docs/**/*.rst` ont été utilisés pour la collecte documentaire. Le diagnostic a enregistré qu’aucune exigence métier exploitable n’avait été identifiée. [Source et licence](https://github.com/untitaker/python-atomicwrites/tree/e05d8c985a10176ad43eefb9c4bfa6d7ab176719)
- **astpretty 3.0.0**, commit `472be812174a2c883ee8e1cab5935e8c32c3a44f`, analyse `f584fbe5c6c941418f7c7f60e6ead94b`. Pytest a collecté **22 tests**, dont **21 réussites et 1 échec**, sans erreur de collecte ni saut. L’assertion de `test_pformat_py38_type_comments` compare une sortie contenant `type_params=[]` à une sortie attendue qui ne contient pas ce champ. `analyze` a renvoyé `1`. Le moteur a classé l’échec `uncertain` et `patch generate` a renvoyé `3`, avec une abstention persistée. Le comportement attendu n’était pas établi par les exigences capturées et l’assertion compare la sortie capturée par `capsys` à une chaîne. Ce cas ne déclenche pas de remplacement littéral justifié. [Source, test et licence](https://github.com/asottile/astpretty/tree/472be812174a2c883ee8e1cab5935e8c32c3a44f)

Les deux clones étaient propres, avec une seule révision récupérée par clone. Les rapports indiquent l’absence de deux références historiques comparables. La vérification a comparé les commits, la sortie de `git status --porcelain=v1 -uall` et les SHA-256 des fichiers, y compris les métadonnées Git. Les copies d’exécution ont été supprimées après les tests.

- **atomicwrites** a conservé 26 fichiers et le même SHA-256 de manifeste `1c92781db7f017cdbb9e0238063fbd256ea631c5750a9b9d66908c79da0f6933`.
- **astpretty** a conservé 21 fichiers et le même SHA-256 de manifeste `651c6a14ef29e88f7959e2b03911ba4ca36031fced11ec88438be81223583317`.

### Commandes de reproduction

`$root` désigne un dossier temporaire indépendant, `$cli` et `$python` désignent le venv de validation. Vérifie les révisions, les licences et le code des tests avant d’autoriser leur exécution.

```powershell
git clone --depth 1 --branch 1.4.1 https://github.com/untitaker/python-atomicwrites.git (Join-Path $root 'atomicwrites')
git clone --depth 1 --branch v3.0.0 https://github.com/asottile/astpretty.git (Join-Path $root 'astpretty')
git -C (Join-Path $root 'atomicwrites') rev-parse HEAD
git -C (Join-Path $root 'astpretty') rev-parse HEAD
```

Pour chaque nom, place-toi dans un dossier distinct des clones. `$runDir` désigne le dossier neuf de preuves de ce projet. La configuration des fournisseurs est facultative. `$analysisId` est le champ renvoyé par `analyze`.

```powershell
$project = Join-Path $root $name
$storage = Join-Path $runDir 'SQLite and artifacts'
$results = Join-Path $runDir 'Raw results'
$bundle = Join-Path $runDir 'Final report bundle'
& $cli detect $project
& $cli inspect $project --storage-dir $storage
if ($name -eq 'atomicwrites') {
    & $cli analyze $project --python $python --backend deterministic --storage-dir $storage --results $results --requirements-glob 'README.rst' --requirements-glob 'docs/**/*.rst'
} else {
    & $cli analyze $project --python $python --backend deterministic --storage-dir $storage --results $results
}
$analysisId = Read-Host 'analysis_id renvoyé par analyze'
& $cli history --project $name --origin external --status completed --json --storage-dir $storage
& $cli show $analysisId --storage-dir $storage
& $cli report --analysis-id $analysisId --storage-dir $storage
if ($name -eq 'astpretty') {
    & $cli patch generate $analysisId --storage-dir $storage
}
& $cli report $analysisId --storage-dir $storage
& $cli report $analysisId --output-dir $bundle --storage-dir $storage
```

Les appels de consultation et d’export ont renvoyé `0`. Chaque commande a démarré un processus. L’export JSON a été comparé au rapport CLI et les identifiants, avertissements et limites ont été retrouvés dans le Markdown. Les commandes pytest de collecte et d’exécution, la base SQLite, les résultats individuels, les XML, les logs et les deux bundles ont été conservés dans le dossier de validation local.

## Parcours de réparation et qualité des rapports

- **Projet sain, sans Git et chemin avec espaces.** Une fixture indépendante valide `detect`, `inspect`, `analyze`, `history`, `show` et `report`. Elle compare les exécutions, le contexte, les artefacts et les avertissements des rapports JSON et Markdown, et vérifie l’intégrité de l’original. [Tests CLI](../tests/integration/test_python_cli_phase_one.py)
- **État local Git.** Une fixture réussit grâce à un fichier source modifié et à une donnée non suivie. Le rapport restitue les deux et l’état `dirty`. Les empreintes et le statut Git restent identiques. [Tests CLI](../tests/integration/test_python_cli_phase_one.py)
- **Correctif source.** Les processus successifs reproduisent l’échec, proposent un `source_patch` par `literal_ast`, relisent les garde-fous, refusent l’application avant approbation, exportent le diff à l’octet près et appliquent la proposition dans la copie après approbation. La validation exige `--trust-project`. Le test ciblé et la suite complète réussissent. Les états de revue et de validation sont relus depuis SQLite. [Tests de réparation](../tests/integration/test_python_repair.py)
- **Test obsolète.** La fixture compare une base saine à une cible conforme à une nouvelle exigence documentée. Elle diagnostique `test_obsolete`, propose et valide un `test_patch` après approbation en préservant l’assertion. [Tests de réparation](../tests/integration/test_python_repair.py)
- **Incertitude et dépendance manquante.** L’abstention et sa raison restent consultables dans le rapport. Une dépendance manquante est enregistrée en `environment_error`. [Tests de réparation](../tests/integration/test_python_repair.py)
- **Régression.** Le test ciblé réussit et une autre entrée échoue dans la suite complète. Le rapport JSON et le Markdown incluent la régression. Les trois exécutions sont historisées. [Tests de réparation](../tests/integration/test_python_repair.py)
- **Artefacts altérés ou absents.** La fixture modifie le diff et supprime un log après validation. Le rapport signale `corrupt` et `missing` et conserve les données SQLite. L’export du bundle omet le diff invérifiable et `patch export` refuse de le restituer. [Tests de réparation](../tests/integration/test_python_repair.py)

## Limites

La réparation externe est conditionnée à une défaillance couverte par le générateur local. Le parcours avec approbation, application et validation a été démontré sur des fixtures indépendantes. Les révisions upstream testées ont donné un cas sain et un cas incertain. Aucun diff upstream n’a été proposé ni validé dans ces deux cas.

Le workspace copié conserve les permissions, l’accès réseau et l’accès aux chemins absolus du compte courant. La copie préserve les fichiers de travail lors des écritures relatives. `--trust-project` autorise l’exécution de la validation. Docker est sondé localement et le mode testé utilise la copie. [Sécurité](SECURITY.md)

La connectivité des fournisseurs, leurs quotas réels et les commandes d’installation sous Linux et macOS n’ont pas été vérifiés au cours du jalon. Le comportement hors ligne et les chaînes de repli ont été testés avec des fournisseurs simulés. [Fournisseurs](LLM_PROVIDERS.md)

## Résultats de la suite et fichiers modifiés

- **Suite complète finale**. `pytest -q -ra -p no:cacheprovider` dans le venv neuf avec les connexions bloquées dans le processus de test. **451 réussites, 2 tests ignorés, 0 échec, 0 erreur en 288,82 s**, code de sortie `0`. Les deux tests ignorés nécessitent Maven. Cinq tests ont été ajoutés depuis la référence et les tests J7 ont été enrichis.
- **Parcours de réparation et nouvelle CLI**. `python -B -m pytest -q -ra -p no:cacheprovider tests/integration/test_python_cli_phase_one.py tests/integration/test_python_repair.py`. **17 réussites en 87,25 s** lors de la vérification ciblée, puis réussite dans la suite complète.
- **S01–S12**. `testrepair verify --scenarios scenarios` a retourné `0` avec **12 résultats attendus sur 12**. La suite complète vérifie également les verdicts simulés contre les labels de référence. [Tests des références](../tests/scenarios/test_reference_validation.py)

Le code du jalon se trouve dans `src/testrepair/cli.py`, `doctor.py`, `evaluation/report_cli.py`, `persistence/store.py`, `repair/cli.py` et `repair/reporting.py`. Les preuves automatisées se trouvent dans `tests/integration/test_python_cli_phase_one.py` et `tests/integration/test_python_repair.py`.

La documentation couvre l’installation, le premier parcours, l’aide CLI, le dépannage, les fournisseurs, la validation et la sécurité. Le lien d’installation conserve le nom déjà utilisé dans le dépôt. [README](../README.md) · [Installation](INSTALLATION.md) · [Guide utilisateur](USER_GUIDE.md) · [Référence CLI](CLI_REFERENCE.md) · [Dépannage](TROUBLESHOOTING.md) · [Fournisseurs](LLM_PROVIDERS.md) · [Tests](TESTING.md) · [Sécurité](SECURITY.md)

## Critères d’acceptation

1. **Vérifié.** `doctor` a lu l’environnement installé et SQLite. Les tests couvrent le stockage absent ou corrompu et le refus de sonder un Docker distant.
2. **Vérifié.** `history` a récupéré les analyses externes après redémarrage. Les fixtures vérifient les filtres, l’ordre et la pagination.
3. **Vérifié.** `report <id>` a généré les bundles des deux dépôts et a signalé les artefacts altérés ou absents dans les tests.
4. **Vérifié.** L’export restitue les octets du diff persisté et rejette le chemin protégé et l’artefact altéré.
5. **Vérifié.** L’aide et la suite complète couvrent les entrées CLI existantes, dont le rapport de diagnostic seul et le rapport de campagne.
6. **Vérifié.** Les deux dépôts indépendants ont utilisé la détection, l’inspection, pytest, le diagnostic et la relecture du rapport.
7. **Vérifié.** Les deux parcours d’analyse sont allés jusqu’à l’export des rapports Markdown et JSON.
8. **Condition non déclenchée.** `atomicwrites` est sain. `astpretty` a produit une abstention justifiée. La génération, l’approbation et la validation d’un correctif pris en charge ont été démontrées sur fixtures.
9. **Vérifié.** Les manifestes de fichiers, les commits et les états Git des clones sont identiques avant et après. Un test vérifie également un dépôt avec des modifications locales.
10. **Vérifié.** Les tests refusent l’application sans approbation et la validation sans `--trust-project`.
11. **Vérifié.** La suite complète du projet fixture détecte une régression après la réussite du test ciblé.
12. **Vérifié.** Les consultations externes et les étapes du correctif fixture sont relues depuis SQLite et les artefacts dans des processus séparés.
13. **Vérifié.** Le venv, les stockages, les sources temporaires et les chemins d’export avec espaces fonctionnent sous Windows.
14. **Vérifié.** L’installation depuis le wheelhouse et le fonctionnement déterministe sans clé ont été reproduits hors ligne.
15. **Vérifié.** Les douze résultats du corpus restent conformes aux références.
16. **Vérifié.** La suite complète ne contient aucun échec. Les deux exclusions historiques concernent Maven.
17. **Vérifié sous Windows.** Les commandes d’installation, `pip check`, `doctor` et le parcours de rapport ont été exécutés. Les liens locaux des neuf documents ont été vérifiés.
18. **Vérifié.** Les permissions du compte, la portée de la copie, le contrôle Docker et l’autorisation d’exécution sont documentés.

Deux dépôts réels ont produit un rapport persistant. La réparation avec validation reste démontrée sur fixtures, puisque les révisions externes n’ont livré aucun cas pris en charge par le générateur.

**COMPLETE**
