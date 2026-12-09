# Guide développeur

Le paquet Python sous `src/testrepair` contient le moteur, la CLI et l’API. `frontend` contient l’application React, les contrats TypeScript, l’adaptateur REST, les tests de composants Vitest et les parcours Playwright. Installer le lock Python et le lock npm avant de lancer les deux services. [Installation](INSTALLATION.md)

## Contrats et données

`testrepair.application.run_analysis` orchestre l’analyse externe pour le client Web et la CLI. L’exécution, le diagnostic, la réparation et les rapports vivent dans le moteur Python. Les routes ajoutent la validation Pydantic et l’ordonnancement. Le client React conserve les états de formulaire et interroge le statut de l’activité pour les opérations longues.

Les modèles SQLite et le code Alembic sont dans `src/testrepair/persistence`. Pour faire évoluer un enregistrement, ajouter une migration et couvrir la lecture d’une base antérieure. Ouvrir la base via `AnalysisStore`. Stocker le contenu téléchargé comme artefact géré et conserver ses métadonnées et son empreinte en base.

Les options utilisateur suivent les schémas de `api/schemas.py`. Mettre à jour la surface correspondante de `frontend/src/types.ts` et `docs/API_REFERENCE.md` lorsque le contrat change. L’API garde les demandes sans chemin d’exécutable arbitraire. Le moteur sélectionne la commande selon le langage et les options validées.

## Cycle de développement

1. Lancer API et Vite dans deux terminaux depuis les emplacements du guide d’installation.
2. Générer une fixture avec `python examples/dashboard_demo.py <répertoire-vide>`.
3. Exécuter `python -m pytest -q -ra` depuis la racine. Depuis `frontend`, exécuter `npm test`, `npm run build` puis `npm run test:e2e`.
4. Pour une modification de lancement Java, préparer le JDK et les caches Maven et Gradle et activer `TESTREPAIR_JAVA_NATIVE=1`.
5. Pour une modification de l’évaluation, vérifier S01–S12 et comparer les métriques avec `evaluation/labels.json`.

Les tests Web créent leur projet et leur stockage dans un répertoire temporaire. Le serveur E2E utilise le Python désigné par `TESTREPAIR_PYTHON` ou `python` sur le PATH et le navigateur Chromium installé par Playwright. `TESTREPAIR_BROWSER=msedge` permet d’utiliser Edge si présent. [Procédure complète](TESTING.md)
