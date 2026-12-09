# TestRepair AI · Validation v1.0.0

Campagne du 9 décembre 2026 (Africa/Tunis). Branche `release/v1.0.0`, base `d2e09cf5b2150bf85dc3c10425efd12ad4732ba3`, avec le diff local du Jalon 13. La validation a utilisé les projets générés décrits ci-dessous et des stockages temporaires.

## Résumé

Groq a accepté une requête de diagnostic réelle et son résultat a été retrouvé via l’API et la CLI. Un correctif relu et approuvé a validé le test ciblé et la suite complète dans les copies, avec la même empreinte du dépôt original. Les **487 tests pytest**, les **19 scénarios du corpus**, **5 tests Vitest** et **4 tests Playwright** ont réussi. Les conteneurs reconstruits ont restauré le même rapport SQLite et le même artefact JUnit après recréation. La mise en ligne requiert l’autorisation de publier les branches et le tag.

## Environnements

- Windows 11 10.0.26200, PowerShell, Git 2.47.0.windows.1. Python 3.13.2, pytest 9.1.1 et SQLite 3.45.3 dans un venv neuf. TestRepair AI 1.0.0, FastAPI 0.166.0 et SQLAlchemy 2.0.59.
- Node.js 24.13.1, npm 11.12.1, Vite 8.4.2, Vitest 5.1.2, Playwright 1.65.2 et Edge 158.0.4370.61. Formats de navigateur de 1280, 768, 390 et 320 px.
- JDK Temurin 17.0.18, Maven 3.9.12 et Gradle 8.10.2 pour les tests natifs JUnit. Caches préparés selon le guide Java. [Java](JAVA_ADAPTER.md)
- Docker Engine 29.7.2 en mode Linux, Compose 5.5.1. Projet Compose isolé `testrepair-jalon13-553a-v100` et port `48263`. [Docker](DOCKER.md)

## 1. Branches Git

- **PASS — Branche courante et branche par défaut.** GitHub annonce `refs/heads/main` sur `origin HEAD`. `main` reste la base des PR et le filtre de push de CI.
- **PASS — Renommages et historique local.** `codex/testrepair-ai-jalons-01-12` → `release/v1.0.0` au commit `d2e09cf`. `codex/yassine-evaluation-references` → `review/partie-a-evaluation-references` au commit `be73f9d`, dans son checkout de références. Le premier suit encore l’ancien nom distant et le second a été créé localement.
- **PASS — Références actives.** Le guide Git utilise les nouveaux noms. Le workflow général cible `main` pour les pushs et accepte les PR. Les références aux noms précédents dans les rapports datés identifient les révisions historiques. [Workflow Git](git-workflow.md) · [CI](../.github/workflows/ci.yml)
- **BLOCKED — Publication des nouveaux noms et suivi distant.** La branche de livraison conserve son suivi `origin/codex/testrepair-ai-jalons-01-12` jusqu’à autorisation de publication. Les commits et l’ancien nom distant sont disponibles pour la revue des PR et liens avant retrait.

## 2. Dashboard

- **PASS — Vues et navigation.** Accueil, nouvelle analyse, historique, projets et paramètres, ainsi que les vues Exécution, Diagnostic, Correctifs et Rapport et artefacts. Le parcours ouvre notamment le projet depuis l’historique, filtre l’historique à partir du graphique, revient par la marque et utilise les liens de détail.
- **PASS — Lisibilité.** Tableau d’activité pleine largeur, distribution des diagnostics avec effectifs et pourcentages, états et actions lisibles, formulaires et couleurs des contrôles cohérents. Les captures proviennent de la fixture créée pendant les tests navigateur. La police Geist du design existant a été conservée. Le détecteur de design signale son utilisation comme choix courant.
- **PASS — Responsive, thème et clavier.** **54 combinaisons** vérifiées sur le build Docker final, avec neuf vues aux largeurs de 1280, 768 et 320 px et les deux thèmes. La largeur du document correspond à celle du viewport. Les tables larges défilent dans leur région. Thème clair conservé après rechargement, préférence de mouvement réduit, accès Tab au lien d’évitement et fermeture de confirmation avec Échap vérifiés.
- **PASS — États et actions API.** Le navigateur a exercé la détection, l’exécution, l’accès aux preuves, l’annulation de la boîte d’approbation, l’approbation, l’application, la validation et les téléchargements Markdown, JSON et artefact. Une analyse terminée avec des tests rouges affiche le résultat des tests initiaux. Une rupture de connexion contrôlée a exercé le chargement, l’erreur et le bouton Réessayer. Le filtre sans correspondance permet la réinitialisation.
- **PASS — Paramètres.** Enregistrement de la configuration par l’API réelle, champ de clé vidé après sauvegarde, indicateur d’état, annulation et confirmation explicite de la sonde. Le test navigateur intercepte la réponse de sonde pour contrôler le message de limite de débit. [Tests navigateur](../frontend/e2e/dashboard.spec.ts) · [Captures du dashboard](DASHBOARD.md)

## 3. Groq

- **PASS — Fournisseur actif unique.** Les chemins CLI et API sélectionnent Groq avant la politique de tentative. Un ordre historique commençant par Gemini, avec d’anciens identifiants présents, n’entraîne que des requêtes à Groq. L’API des sondes rejette les fournisseurs retirés avec HTTP 422. La lecture des anciens appels et la structure historique des réglages restent compatibles.
- **PASS — Connexion réelle.** `POST /api/settings/llm/test` avec `provider: "groq"` et confirmation → `responded` en **0,716 s** avec la configuration privée existante.
- **PASS — Diagnostic réel et persistance.** Analyse `d56f20c7f88f43cdb63e3d632fd7fb9f`. HTTP **200**, modèle demandé et servi `openai/gpt-oss-20b`, délai **3,677 s**, **1 105** jetons d’entrée et **299** de sortie, statut `accepted`, une décision acceptée et catégorie `bug_probable`. La ligne `root_cause_diagnostic` est lue à l’identique depuis le rapport API, `testrepair show` dans un processus distinct et SQLite.
- **PASS — Défaillances contrôlées.** Transport de test pour HTTP 401, HTTP 429 (débit et quota), dépassement de délai et HTTP 503. Les deux parcours applicatifs vérifient le repli déterministe et l’absence d’appel aux anciens fournisseurs. La suite historique couvre aussi le JSON invalide, les violations de schéma et le rejet des modèles hors politique.
- **PASS — Expurgation.** La recherche des valeurs effectives de configuration dans les réponses, les rapports, les artefacts, les journaux et les fichiers SQLite a réussi. Les corps d’erreur qui contiennent une valeur sensible de test se réduisent à un motif prédéfini. [Tests de l’API](../tests/integration/test_local_api.py) · [Politique Groq](LLM_PROVIDERS.md)

## 4. Docker

- **PASS — Build et démarrage neuf.** Compose a construit le code source du jalon. Images `sha256:11615f9ae7ce…` (API) et `sha256:898ea571c53c…` (frontend). Les deux services passent à `healthy` avec un volume neuf. Nginx sert la page React, sa ressource JS, un lien profond et les routes API, OpenAPI et santé.
- **PASS — Arrêt et recréation.** `docker compose stop --timeout 30` a produit les traces de fin du serveur et des codes de sortie **0** pour les deux services. Les identifiants des deux conteneurs ont changé après `up --force-recreate` et les deux services sont revenus à `healthy`.
- **PASS — Données persistées.** L’analyse `5dfa5bcd28694ab29e8b80883187ff3f` est visible dans l’historique CLI et API. Le rapport JSON et les **11 artefacts** se retrouvent après recréation. Empreinte SHA-256 identique pour l’XML JUnit `f640e61189070d83f9013f648b533f1b8e8ce2950fd5d4ad4c81b00e9108c2c4`.
- **PASS — Accès et déploiement.** Publication sur `127.0.0.1:48263`, API sous l’UID `10001`, montage `/projects` en lecture seule. Les octets de la fixture hôte correspondent avant et après. La configuration persistante et les chemins du conteneur sont documentés. [Guide Docker](DOCKER.md)

## 5. Régressions

- **PASS — Suite historique complète Python/API avec tests JUnit natifs.** **487 réussites, 0 échec, 0 erreur, 0 test ignoré** en 712,38 s. Les parcours Maven et Gradle ont exécuté JUnit, dont l’analyse Maven via l’API, l’application en copie et la validation par outil de build. Les premiers lancements avaient forcé un répertoire de configuration qui prévalait sur celui d’un test de clé et activé le décodage UTF-8 du parent face à un sous-processus en locale Windows. Les deux tests concernés et la suite complète ont réussi avec le profil temporaire et la locale par défaut. Starlette signale un avertissement de dépréciation lié à `httpx` dans son client de test.
- **PASS — Benchmarks S01–S12 et S13–S18.** Les 18 scénarios ont donné une base verte et la rupture attendue sur l’état cible. `verify --scenarios scenarios` et `verify --scenarios scenarios-extended` ont terminé avec succès.
- **PASS — Benchmark Spring S19.** Maven a donné **2 tests de base réussis** puis `verify --scenarios scenarios-spring` a confirmé `S19  before=0  after=1  ok`. Le cache initial avait des dépendances Surefire 3.1.2 manquantes et le transport Java direct a rencontré un problème DNS. Le cache temporaire a été complété à partir de Maven Central avec contrôle des sommes SHA-1. Le rejeu final a utilisé Maven hors ligne.
- **PASS — React.** `npm ci` a installé 117 paquets et indiqué zéro vulnérabilité connue. TypeScript/Vite ont construit le bundle. **5 Vitest réussis**, **4 Playwright réussis** en 56,7 s sur le build final. [Commandes de test](TESTING.md)

## 6. Installation propre

- **PASS — CLI et API Windows.** Installation du lock et du paquet dans un venv neuf. `pip check`, `testrepair --help`, `doctor` et la santé Uvicorn ont fonctionné. Le stockage est initialisé par l’application à la première utilisation.
- **PASS — Frontend et Linux conteneurisé.** Installation npm dans un dossier vierge avec le lock officiel. Image Linux avec installation non éditable à partir du code source. Le guide fournit les commandes de démarrage, les variables et la séparation des chemins.
- **PASS — Configuration.** Validation du fichier privé en lecture, de l’usage d’une configuration distincte pour les tests, du formulaire Groq et de `TESTREPAIR_API_URL` pour le proxy local. Le démarrage et la démonstration déterministe fonctionnent sans identifiant LLM. [Installation](INSTALLATION.md) · [Variables d’exemple](../.env.example)

## 7. Sécurité et intégrité

- **PASS — Approbation explicite.** Le correctif de l’analyse Groq remplace uniquement le retour `1` par `2` dans `billing/fees.py`. Sept garde-fous ont réussi. Application avant approbation → HTTP 409, approbation sans confirmation → HTTP 422, validation sans autorisation d’exécution → HTTP 422. La décision de revue est consignée avant l’application à la copie.
- **PASS — Validation et intégrité de la fixture.** Avant correctif, **1 échec et 1 réussite**. Dans la copie, **1/1** test ciblé puis **2/2** en suite complète réussis. Comparaison sans régression sur cette fixture. Le SHA-256 du manifeste intégral du dépôt original est `cb4d06966aa2e362989dc626436a61be81b623cf62966c0224a48bcbf80968b6` avant et après. Le HEAD `0677ca114914…` et le fichier non suivi `working-tree-note.txt` sont préservés. La preuve d’intégrité Python vient de ce manifeste et de Git. Le champ `original_integrity` du rapport Python vaut `null`. Le test de régression distinct vérifie qu’une suite complète rouge après la réussite de la cible bloque le verdict.
- **PASS — Entrées, permissions et rapports.** Les tests API vérifient le refus d’une origine non autorisée et la validation des champs. Le parcours réel télécharge le rapport Markdown et JSON après la validation. Le test Docker vérifie aussi l’intégrité du montage et la conservation de l’historique. [Sécurité](SECURITY.md) · [Test de régression](../tests/integration/test_python_repair.py)

## 8. Documentation

- **PASS — Démarrer et exploiter.** README, installation, Groq Free et déploiement Docker actualisés.
- **PASS — Parcours utilisateur.** Vue du dashboard avec trois captures et procédure de démonstration utilisant une fixture indépendante.
- **PASS — Dossier de version.** Guide des branches, changelog, limites et preuves de validation. [README](../README.md) · [Démonstration](USER_GUIDE.md#démonstration-du-tableau-de-bord) · [Changelog](../CHANGELOG.md) · [Limites connues](KNOWN_LIMITATIONS.md)

## Commandes et preuves

Depuis la racine TestRepair AI. `$trRoot` désigne le dossier temporaire de campagne contenant les journaux et lanceurs. Les blocs décrivent les invocations utilisées et leurs réglages de validation.

```powershell
$trRoot = Join-Path $env:TEMP 'tr-m13-553a193d'
$trPython = Join-Path $trRoot 'venv-clean/Scripts/python.exe'
& $trPython -m pip install -r requirements.lock
& $trPython -m pip install --no-build-isolation --no-deps -e .
& $trPython -m pip check
& "$trRoot/venv-clean/Scripts/testrepair.exe" --help
& "$trRoot/venv-clean/Scripts/testrepair.exe" doctor
& $trPython -B "$trRoot/regression_runner.py" --basetemp "$trRoot/pytest-validation-full"
& $trPython -B -m testrepair.cli verify --scenarios scenarios
& $trPython -B -m testrepair.cli verify --scenarios scenarios-extended
& $trPython -B "$trRoot/spring_cache_check.py" cache
$env:MAVEN_OPTS = "-Dmaven.repo.local=$trRoot/s19-ready-cache"
& $trPython -B -m testrepair.cli verify --scenarios scenarios-spring
& $trPython -B "$trRoot/real_groq_gate.py"
git ls-remote --symref origin HEAD
git -c core.safecrlf=false diff --check
& $trPython -B "$trRoot/check_delivery.py"
```

Le lanceur de régression exécute `python -B -m pytest -q -ra -p no:cacheprovider` avec `TESTREPAIR_JAVA_NATIVE=1`, Maven et Gradle dans le PATH, les caches préparés et un profil de test. Il retire les réglages fournisseur du processus de validation. Les vérifications du corpus Java utilisent Maven avec `-o` et les fichiers de paramètres vides préparés pour la campagne. Le contrôle Groq réel reprend la configuration privée existante et utilise une base distincte. Le script effectue `POST /api/projects/detect`, `POST /api/analyses` avec `backend: "ai"`, lit le rapport et le diff, puis appelle séparément `/patch/approve`, `/patch/apply` et `/patch/validate`. Les deux rapports sont téléchargés. La réouverture API et `python -m testrepair.cli show <id> --storage-dir <stockage>` relisent l’analyse.

```powershell
$env:TESTREPAIR_PYTHON = $trPython
$env:TESTREPAIR_BROWSER = 'msedge'
$env:TESTREPAIR_CAPTURE_DIR = "$trRoot/captures-v100"
$env:TESTREPAIR_E2E_ROOT = "$trRoot/e2e-v100"
Push-Location "$trRoot/frontend-clean"
npm.cmd ci
npm.cmd run build
npm.cmd test
npm.cmd run test:e2e
Pop-Location

$env:TESTREPAIR_DOCKER_PROJECTS = "$trRoot/docker-projects"
$env:TESTREPAIR_DOCKER_PORT = '48263'
$env:TR_M13_DOCKER_PROJECT = 'testrepair-jalon13-553a-v100'
docker compose --env-file "$trRoot/compose-validation.env" -p $env:TR_M13_DOCKER_PROJECT config --quiet
docker compose --progress plain --env-file "$trRoot/compose-validation.env" -p $env:TR_M13_DOCKER_PROJECT build
& $trPython -B "$trRoot/docker_gate.py"
```

Le lanceur Docker utilise le même projet Compose pour `up --no-build --wait --wait-timeout 90`, `exec -T api testrepair history --json`, `stop --timeout 30`, `logs --no-color api frontend`, `up --force-recreate --no-build --wait --wait-timeout 90`, puis `down`. Il compare le rapport et l’empreinte de l’artefact avant et après. Pour le contrôle responsive, le projet Compose a été relancé avec ses volumes, puis `python -B responsive_gate.py` a ouvert les neuf routes dans Edge via Playwright Python. Le dossier temporaire contient `docker-proof.json`, `docker-events.log`, `responsive-proof.json`, `real-groq.log`, le `proof.json` et les exports du parcours Groq, ainsi que les journaux pytest, Vitest, Playwright et Docker.

## 9. Verdict

- **PASS — Candidat v1.0.0 validé localement.** Le code, l’installation et les parcours testés sont prêts pour la revue de livraison.
- **BLOCKED — Publication v1.0.0.** La synchronisation des nouveaux noms sur GitHub et la création du tag attendent l’autorisation explicite. `main` reste le point d’intégration.

Les contrôles navigateur portent sur Edge et les contrôles de démarrage sur Windows et le conteneur Linux. La gratuité du compte se vérifie côté organisation Groq. [Limites](KNOWN_LIMITATIONS.md)
