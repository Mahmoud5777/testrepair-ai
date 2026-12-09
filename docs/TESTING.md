# Tests de TestRepair AI

## Suite locale

Depuis le dépôt, utilise l’environnement virtuel du projet. Cette commande exécute les tests du moteur, du corpus et des adaptateurs.

```powershell
.\.venv\Scripts\python.exe -B -m pytest -q -ra -p no:cacheprovider
```

Sous Linux et macOS, remplace le chemin de l’interpréteur par `.venv/bin/python`. Les tests de fournisseurs utilisent un transport simulé et la suite Python fonctionne sans clé API.

## Parcours CLI Python et benchmark

Les tests d’intégration construisent leurs projets Python dans des répertoires temporaires et lancent pytest sur ces fixtures.

```powershell
.\.venv\Scripts\python.exe -B -m pytest -q -ra -p no:cacheprovider tests/repair tests/integration/test_python_repair.py tests/integration/test_python_cli_phase_one.py
.\.venv\Scripts\python.exe -B -m testrepair.cli verify --scenarios scenarios
```

Les fixtures couvrent le projet sain sans Git, un dépôt modifié avec un fichier non suivi, le correctif source, le test obsolète, la dépendance manquante et l’abstention. Le cas de régression fait réussir le test ciblé et échouer un autre test de la suite complète. Avec un historique ciblé, la validation reste non concluante même si la suite actuelle passe.

Les vérifications CLI relisent SQLite depuis de nouveaux processus. Elles couvrent la revue, l’application, l’export exact du diff, les rapports Markdown et JSON, les fichiers manquants ou altérés et les chemins avec espaces. Les empreintes du projet et l’état Git sont comparés avant et après. Le test de migration vérifie les données conservées depuis `0002`.

`tests/scenarios/test_reference_validation.py` compare les verdicts S01–S12 aux labels versionnés. La commande `verify` exerce en complément les anciens tests sur les versions initiales et cibles. Les tests historiques qui dépendent de Maven nécessitent un Maven local. [Résultats du Jalon 8](MILESTONE_8_VALIDATION_REPORT.md)

## API et navigateur

Les tests d’intégration de l’API créent des projets et des bases temporaires. Ils couvrent le parcours Python complet, la lecture après redémarrage et déplacement du projet, l’annulation, les erreurs d’API, l’exécution JUnit avec Maven et les réglages avec transport fournisseur simulé.

~~~powershell
.\.venv\Scripts\python.exe -m pytest -q -ra tests/integration/test_local_api.py
$env:TESTREPAIR_PYTHON = (Resolve-Path .\.venv\Scripts\python.exe).Path
Set-Location frontend
npm.cmd ci
npm.cmd test
npm.cmd run build
npm.cmd exec -- playwright install chromium
npm.cmd run test:e2e
~~~

Depuis POSIX, employer le Python du venv, `cd frontend` et `npm`. Les parcours démarrent l’API et le build React avec un stockage temporaire. Ils couvrent détection, revue, application en copie, validation, exports, historique filtré, navigation clavier, tailles d’écran et persistance du thème. Le navigateur utilise le diagnostic déterministe et intercepte la sonde Groq pendant le test de réglages. Le transport HTTP Groq est contrôlé dans les tests des erreurs fournisseur. [Validation réelle Groq](MILESTONE_13_VALIDATION_REPORT.md)

Pour inclure les tests JUnit natifs, préparer les caches Maven et Gradle et définir `TESTREPAIR_JAVA_NATIVE=1` avant de lancer pytest. S’assurer que `mvn`, `gradle` et le JDK adapté sont visibles du processus. [Adaptateur Java](JAVA_ADAPTER.md)

## Dépôts externes

La validation manuelle du Jalon 8 utilise deux révisions publiques fixées. Vérifie leur provenance et leur code avant toute exécution. Le rapport enregistre la décision de confiance, les révisions, les commandes, les résultats et les empreintes. La suite automatisée utilise ses propres fixtures temporaires pour rester reproductible sans récupérer ces dépôts. [Protocole et résultats](MILESTONE_8_VALIDATION_REPORT.md)
