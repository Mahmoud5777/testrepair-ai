# Architecture de TestRepair AI

## Tableau de bord et API locale

~~~text
React ── HTTP ── FastAPI ── Services d’application ── Moteur Python / Java
                                        │                      │
CLI ────────────────────────────────────┘               SQLite + artefacts
~~~

`testrepair.application.run_analysis` orchestre l’exécution en copie, le diagnostic et la proposition facultative. La CLI et l’API partagent cette orchestration et les services de rapport et de réparation. La détection et le moteur lisent les marqueurs de chaque projet. Le client React consulte le stockage actif par HTTP et présente les décisions de l’opérateur.

Une file avec deux agents et huit opérations simultanément admises enregistre l’état de chaque activité en SQLite. La révision Alembic `0005` ajoute le champ JSON `Analysis.activity`. Les étapes publiées et les points d’annulation sont propagés lors de la copie et de l’exécution. Au démarrage, un verrou empêche deux instances API d’ouvrir le même stockage en tant qu’ordonnanceurs. Les opérations restées actives sont marquées interrompues. Les résultats déjà persistés restent consultables.

Les préférences d’exécution et les identifiants de fournisseurs sont conservés dans le répertoire de configuration utilisateur. Les réglages effectifs donnent la priorité aux variables d’environnement. Le serveur renvoie la présence et la source de la clé. [Développeur](DEVELOPER_GUIDE.md) · [API](API_REFERENCE.md) · [Données](DATA_STORAGE.md)

## Diagnostic des projets Python externes

`run-project --persist` enregistre les exécutions pytest et leurs artefacts. Le worker relève les observations de test. Le runner les valide et conserve les exigences et l’état Git avec l’exécution. Plus tard, `DiagnosticService` relit les artefacts, rassemble les faits techniques et compare les états enregistrés si une analyse de base est disponible.

`PythonDiagnosisEngine` relie une observation à une exigence applicable et évalue la conclusion métier. En mode IA, le service soumet des identifiants de preuves et des hypothèses au fournisseur sélectionné. Il valide la décision et ses citations, construit le rapport Pydantic et le stocke par exécution. `report --analysis-id` relit ce rapport indépendamment du processus qui l’a produit. [Rapport et preuves](FAILURE_DIAGNOSIS.md)

## Réparation Python avec revue

Le runner conserve une empreinte de la copie Python persistée et des fichiers observés lors de l’échec. Le générateur de `testrepair.repair` relie une proposition à ce diagnostic et à ces empreintes. Le parseur de diff et les contrôles AST vérifient le changement. Le service conserve ensuite l’approbation ou le rejet avec la proposition, et procède à l’application sur une nouvelle copie après approbation.

Le validateur part de la copie approuvée. Le test ciblé et la suite complète ont chacun une copie, une exécution SQLite et des artefacts pytest. Le rapport réunit ces résultats avec la comparaison d’avant et après. [Cycle de vie dans la CLI](CLI_REFERENCE.md) · [Limites d’exécution](SECURITY.md)

## Pipeline du benchmark historique

1. Le chargeur prépare les sources, les anciens tests et les exigences cibles. Git produit un diff des instantanés Python. Les anciens tests tournent dans une copie temporaire de la version cible.
2. Le collecteur pytest distingue les erreurs de collecte et les échecs de test. Le pipeline transmet ces données, le diff, les sources et les exigences à l’analyseur dans un `RepairContext`. Les références d’évaluation restent en dehors de ce contexte.
3. L’analyseur retourne un diagnostic et éventuellement une proposition de modification. Git vérifie son application aux fichiers de test autorisés. Le contrôleur préserve la structure des fonctions, les vérifications et la syntaxe, puis pytest relance toute la suite sur une copie neuve.
4. Le pipeline enregistre la décision technique et les preuves de chaque tentative. Une nouvelle tentative part des mêmes sources et anciens tests. Deux appels maximum sont possibles par scénario et par variante de prompt.

Le contrôle statique favorise les modifications localisées et peut rejeter une réécriture légitime. L’évaluation examine indépendamment les exigences et la qualité des vérifications conservées. Les copies temporaires servent à la reproductibilité. L’essai est prévu pour les scénarios et les propositions de code du projet pédagogique.

## Organisation du code

- `contracts/` contient les types du pipeline, les schémas JSON et leurs exemples. `src/testrepair/contracts/` contient les types de l’API historique du composant IA, avec leurs propres validations. Le service IA convertit les propositions au format du pipeline.
- `src/testrepair/evaluation/` contient l’implémentation du rapport, des verdicts et des métriques. `evaluation/` contient les labels, les références et les points d’entrée compatibles avec les premières versions.
- La sous-commande `testrepair report` lit les traces, applique les verdicts et exporte le rapport. Les prompts P1 et P2 sont embarqués dans le paquet Python sous `src/testrepair/ai/prompts/`.

## Scénario

`scenarios/Snn/` contient les instantanés Python `before/` et `after/`, les anciens tests sous `tests/`, les exigences cibles `requirements.md` et le `manifest.json`. Le manifeste déclare `scenario_id` et les fichiers modifiables `allowed_test_files`. Les fichiers de test existants nommés test_*.py ou case_*.py peuvent être déclarés comme cibles de patch. Les tests importent les modules depuis la racine de l’instantané.

Yassine maintient le système, ses six scénarios, le pipeline, la CLI et les traces. Le binôme fournit les prompts, le fournisseur de modèle et l’évaluation. [Interface commune](../contracts/README.md)
