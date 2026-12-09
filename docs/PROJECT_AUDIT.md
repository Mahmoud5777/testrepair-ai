# TestRepair AI — Jalon 0, audit du projet existant

**État audité le 8 décembre 2026.** Dépôt local `testrepair-ai`, branche `chore/hygiene`, commit `c47583739882` et changements locaux Spring Boot inclus dans la lecture et la suite de tests. Le dossier `TEST` contient des documents de préparation. L’audit s’appuie sur le dépôt qui contient le prototype.

**Conclusion.** Le prototype exécute de vrais tests sur les instantanés d’une bibliothèque Python fictive et de quelques autres projets simulés. La CLI exige un identifiant `Snn` et une structure de scénario. Le nouveau plan vise une CLI capable d’analyser un dépôt Python fourni par l’utilisateur, puis une extension à Java et à une interface locale. Le premier critère du jalon est vérifié dans l’environnement existant. La détection d’un projet externe reste à développer.

## 1. Inventaire et état initial

```text
testrepair-ai/
├── README.md, pyproject.toml, requirements.txt, requirements.lock
├── src/testrepair/
│   ├── cli.py
│   ├── pipeline/             plan d’exécution, adapters, Git, copies et garde-fous
│   ├── ai/                   prompts P1/P2, fournisseur simulé et client HTTP
│   ├── contracts/            types et validation de l’API IA historique
│   └── evaluation/           lecture des campagnes, verdicts et export
├── contracts/                contrats 1.0 du pipeline, schémas JSON et exemples
├── sut/                      bibliothèque Python de démonstration et ses tests
├── scenarios/                corpus initial S01–S12
├── scenarios-extended/       corpus supplémentaire S13–S18
├── scenarios-spring/         S19, présent dans les changements locaux
├── evaluation/, handoff/     labels, références et contrôles indépendants
├── tests/                    IA, chaîne d’exécution, intégration et évaluation
├── results/, reports/        traces et rapports de campagnes publiés
├── docs/
└── .github/workflows/        CI Python et vérifications Java
```

- Le paquet `testrepair-ai` 1.0.0 utilise setuptools, requiert Python ≥ 3.11 et dépend de pytest 9.1.1. `requirements.txt` délègue au fichier de versions verrouillées. Git sert au diff et à l’application des patchs. La CI Python cible Windows et Ubuntu en Python 3.11 et 3.12. [Configuration du paquet](../pyproject.toml) · [Dépendances verrouillées](../requirements.lock) · [CI Python](../.github/workflows/ci.yml)
- La CLI `argparse` expose `run`, `run-all`, `verify`, `summary` et `report`. `--scenarios` change le répertoire du corpus, dont les entrées gardent le format `Snn`, `manifest.json`, `requirements.md`, `before/`, `after/` et `tests/`. Le manifeste donne la liste des fichiers de test modifiables. [CLI](../src/testrepair/cli.py#L76) · [Chargeur](../src/testrepair/pipeline/scenarios.py#L67)
- Le dossier de travail contient des modifications locales de la CI et du guide Java, du garde-fou Java et du registre des langages, ainsi que S19 et ses tests Python de contrôle. Le rapport porte sur cet état de travail, qui diffère du seul commit de référence. [Guide Java](multi-language.md) · [Tests du garde-fou Spring](../tests/pipeline/test_spring_guard.py)

## 2. Architecture et parcours observés

1. L’opérateur choisit un scénario depuis la CLI. Le chargeur lit les deux instantanés. Le diff provient de `git diff --no-index` sur des copies temporaires de `before/` et `after/`. La commande `verify` exécute les anciens tests sur les deux versions. [Diff des instantanés](../src/testrepair/pipeline/git_diff.py#L20) · [Vérification des versions](../src/testrepair/pipeline/runner.py#L326)
2. `run` exécute les anciens tests sur la version cible. En présence d’échecs exploitables, il prépare les fichiers de source et de test du scénario, les traces, le diff et les exigences, puis appelle l’analyseur. Le fournisseur simulé est le choix par défaut. Le client HTTP Chat Completions permet aussi des appels réels et a servi à la campagne Groq publiée. [Orchestration du scénario](../src/testrepair/pipeline/runner.py#L147) · [Client HTTP](../src/testrepair/ai/real_provider.py#L111) · [Campagne publiée](../results/ai/final-release-20261207/p1-synthesis.md)
3. Une proposition de modification de test passe par le contrôle des chemins, le contrôle statique des assertions et Git. Après validation des garde-fous, le prototype applique le diff sur une nouvelle copie temporaire et relance les tests automatiquement. Il compare aussi la collecte et le nombre de tests ignorés. [Application du patch de test](../src/testrepair/pipeline/patch_guard.py#L338) · [Réexécution et contrôles](../src/testrepair/pipeline/runner.py#L208)
4. Le prototype conserve les résultats et les preuves sur disque par identifiant d’exécution. `summary` relit les `result.json`. `report` combine ces traces, les références et les verdicts pour évaluer les campagnes P1/P2. Dans le contrat 1.0, `before_summary` et `after_summary` désignent l’exécution sur la version cible avant et après patch. Les futures références Git `base` et `head` ont une autre signification. [Écriture des traces](../src/testrepair/pipeline/result_writer.py) · [Contrat 1.0](../contracts/README.md) · [Rapport de campagne](../src/testrepair/evaluation/reporting.py)

Le mode `run`, la démonstration et le rapport de campagne servent à la recherche et à l’évaluation. Le futur parcours d’analyse recevra un chemin de projet et des options d’exécution. Les consommateurs seront d’abord les utilisateurs de la CLI, puis ceux de l’interface locale.

## 3. Corpus vérifié

Chaque cas contient deux versions, une exigence cible, des tests existants et un manifeste. Les labels et les références de correction sont conservés dans les répertoires d’évaluation et de remise.

- **S01–S06, évolution documentée et test obsolète.** S01 renomme la méthode de recherche, S02 change le mot-clé de quantité, S03 change la représentation du résultat, S04 déplace la classe, S05 change l’exception publique et S06 passe de trois à cinq emprunts actifs.
- **S07–S10, régression injectée.** S07 augmente le stock lors d’un emprunt, S08 refuse le dernier exemplaire, S09 accepte un identifiant dupliqué et S10 accepte un double retour.
- **S11–S12, contrat ambigu.** S11 laisse ouverte la limite d’emprunts approuvée et S12 laisse ouverte la représentation publique attendue. Le rapport Groq historique documente pour S12 un passage technique des tests avec un verdict fonctionnel non résolu. [Scénarios](scenarios.md) · [Labels](../evaluation/labels.json) · [Verdicts historiques](../results/ai/final-release-20261207/campaign_report.md)

Les cas S13–S16 étendent les fixtures Python. S17 et S18 exercent Maven/JUnit avec un test obsolète puis une régression. S19 est une fixture locale Spring Boot `@WebMvcTest`. Les scénarios restent des données de benchmark séparées de la détection des projets externes. Leur emplacement actuel est conservé pendant la migration pour maintenir les commandes, tests et rapports historiques. [Corpus étendu](../scenarios-extended/) · [Intégration multilangage](../tests/integration/test_multilanguage.py) · [Corpus Spring local](../scenarios-spring/S19/)

## 4. Écarts, réutilisation et risques de régression

### Entrée projet et Git — prioritaire

Le prototype reconnaît une convention de scénarios. Réutiliser les contrôles de chemins et les vérifications du diff, puis introduire une entrée `detect/analyze <path>` qui lit les marqueurs de projet Python. Résoudre et enregistrer les références réellement analysées, l’état des changements non committés et l’option choisie pour les inclure. Pour un projet sans Git, analyser l’état capturé, signaler l’absence de référence de comparaison et réduire la confiance du diagnostic. La confusion entre base Git et « avant patch » invaliderait la comparaison et les rapports historiques. [Chargeur de scénarios](../src/testrepair/pipeline/scenarios.py) · [Diff actuel](../src/testrepair/pipeline/git_diff.py) · [Sens historique des résultats](../contracts/README.md)

### Exécution et confidentialité — prioritaire

Le worker pytest impose son propre `pytest.ini`, `tests/` et la convention `test_*.py` ou `case_*.py`. Réutiliser le sous-processus, le délai et la collecte existante pour le benchmark. L’adaptateur destiné aux dépôts externes doit conserver leur configuration, leur environnement choisi et leurs ressources. Il doit produire un JUnit XML brut, des résultats normalisés et une distinction entre un test rouge et une erreur d’environnement. S04 et S05 montrent qu’une erreur de collecte peut aussi révéler une évolution légitime. La copie temporaire et le filtrage de quelques variables limitent l’exposition des données. L’exécution de code externe non fiable requiert le profil d’isolation prévu dans le plan. Le contexte de scénario et ses fichiers complets sont aujourd’hui sérialisés dans `analysis.json`. Exclure les fichiers sensibles, sélectionner des extraits et les expurger avant envoi ou stockage. [Worker pytest](../src/testrepair/pipeline/pytest_worker.py#L45) · [Environnement du sous-processus](../src/testrepair/pipeline/pytest_runner.py#L26) · [Journal d’analyse](../src/testrepair/pipeline/result_writer.py#L21)

### Réparation contrôlée — prioritaire

Réutiliser le contrôle du diff, la liste de fichiers autorisés, le garde-fou AST Python et la détection des changements de collecte. Le produit doit conserver la proposition, recueillir l’approbation et vérifier que le patch correspond à la révision examinée avant application dans le workspace. Distinguer `test_patch` de `source_patch`. Le garde-fou actuel couvre les modifications de tests du scénario. La branche `source_patch` demande des règles propres et une validation ciblée puis complète lorsque possible. Supprimer une assertion ou manquer un test pourrait faire passer une réparation incorrecte. [Garde-fou Python](../src/testrepair/pipeline/patch_guard.py#L289) · [Contrôle après réexécution](../src/testrepair/pipeline/runner.py#L237)

### Contrats, configuration et fournisseurs

Deux familles de dataclasses coexistent. L’identifiant `scenario_id` et la catégorie `incertain` font partie des contrats historiques. La séparation entre catégorie métier et statut technique existe déjà, sous d’autres valeurs pour certains statuts. Garder les schémas 1.0 pour les consommateurs des campagnes, et valider les nouveaux échanges avec des contrats Pydantic versionnés utilisant `uncertain`. Réutiliser l’interface du fournisseur, le parseur, le masquage de clé et les traitements de délai et d’erreurs HTTP. Le client actuel cible un seul point d’accès configuré par exécution. La nouvelle configuration et l’orchestrateur devront gérer Groq, Gemini et OpenRouter dans l’ordre, selon les erreurs opérationnelles. La correction d’une réponse mal formée sur le même fournisseur a sa propre limite d’essais. Un résultat `uncertain` déclenche l’abstention. [Contrats pipeline](../contracts/models.py) · [Contrats IA historiques](../src/testrepair/contracts/models.py) · [Configuration actuelle](INSTALLATION.md#fournisseur-du-benchmark) · [Client et reprises](../src/testrepair/ai/real_provider.py#L264)

### Historique et rapports

Réutiliser les identifiants d’exécution, les chemins relatifs sous un dossier d’artefacts, l’écriture atomique des JSON et la distinction entre trace technique et verdict. L’historique de produit doit indexer les analyses, les exécutions et les résultats individuels, les diagnostics, les appels LLM, les patchs et leurs validations. Le `report` existant évalue un corpus avec labels. Le rapport d’une analyse externe doit s’appuyer sur les preuves de cette analyse et rester consultable après déplacement du dépôt d’origine. [Écriture des JSON](../src/testrepair/pipeline/result_writer.py#L11) · [Rapport d’évaluation](../src/testrepair/evaluation/reporting.py#L190)

### Java et interface locale

L’interface `TestLanguage` et le runner Java sont des points de départ. Le runner sélectionne Maven ou Gradle à la racine si l’outil existe, puis cherche des XML dans deux répertoires conventionnels. Les wrappers, le multi-module, Failsafe et la conservation des XML restent à couvrir. Le garde-fou Java procède par jetons. Garder ces travaux et fixtures pour la phase Java. FastAPI et React viendront consommer les mêmes services et données que la CLI une fois le parcours Python validé. [Interface des langages](../src/testrepair/pipeline/languages.py#L17) · [Runner JUnit](../src/testrepair/pipeline/junit_runner.py#L36) · [Limites Java](multi-language.md#limites-connues)

## 5. Fondations proposées

- **Architecture.** Conserver le paquet `src/testrepair` et faire évoluer ses points d’entrée. Ajouter progressivement un service applicatif indépendant des interfaces pour orchestrer détection, Git, tests, contexte, diagnostic, revue, validation et rapport. Les adaptateurs fournissent des résultats normalisés. Le corpus et ses verdicts restent derrière le parcours d’évaluation. Centraliser la configuration et l’accès aux fournisseurs avant de brancher l’API et l’interface locale.
- **Contrats Pydantic à implémenter.** Définir `AnalysisRequest` (chemin, références facultatives, politique de copie, exigences et sélection), `Project` et `Analysis` (identités et entrée effectivement analysée), `TestExecution` et `TestCaseResult` (référence `base/head/validation`, commande, résultat, durée et preuves), `Diagnosis` et `LLMCall` (catégorie, preuves, fournisseur et tentatives), `Patch` et `Validation` (type, fichiers, révision, approbation et résultat). L’erreur `environment_error` appartient au statut technique. Les catégories métier sont `test_obsolete`, `bug_probable` et `uncertain`. Maintenir un adaptateur de lecture pour `incertain` dans les résultats du corpus et versionner les nouveaux formats publics.
- **Configuration à implémenter.** Valider les options de test et d’isolation, les chemins de données, la priorité des fournisseurs, leurs modèles, délais et reprises. Prévoir un `.env.example` sans valeurs secrètes. Résoudre les clés côté backend, stocker uniquement des réglages non secrets et tester hors ligne avec des réponses contrôlées. La nouvelle commande d’analyse doit indiquer la configuration manquante de façon explicite.
- **Persistance à implémenter.** Utiliser SQLite avec SQLAlchemy et des migrations Alembic. Créer l’enregistrement d’analyse avant le lancement. Persister chaque exécution et ses résultats normalisés au cours de l’analyse, y compris les étapes échouées et les diagnostics d’environnement. Écrire les artefacts par identifiant d’analyse dans un répertoire géré et référencer leurs chemins relatifs en base après écriture complète. Conserver les rapports et preuves nécessaires à la lecture d’un historique indépendant du chemin d’origine. Garder les résultats 1.0 lisibles pour l’évaluation.
- **Structure des tests.** Conserver `tests/ai`, `tests/pipeline`, `tests/scenarios`, `tests/evaluation` et les références existantes. Ajouter au fil des jalons des tests de contrats, de persistance et d’intégration, puis une fixture Python indépendante du corpus, avec configuration réelle et chemin Windows contenant des espaces. Couvrir les références Git, les changements locaux, le projet sans Git, les erreurs d’environnement, le redémarrage, la revue du patch et l’abstention. Maintenir `verify` en CI pour les douze scénarios. [Configuration pytest](../pyproject.toml) · [Suite du projet](../tests/) · [Vérification CI](../.github/workflows/ci.yml)

## 6. Migration proposée

1. **Jalon 1, persistance.** Mettre en œuvre les contrats nécessaires à la première migration et le stockage des analyses. Le premier contrôle consiste à fermer le processus puis à rouvrir l’analyse et retrouver ses données et ses artefacts. Conserver les formats du corpus.
2. **Jalons 2–3, analyse d’un projet Python.** Valider un chemin externe, capturer les versions et exécuter pytest avec la configuration du projet. Persister base et head quand la comparaison est possible. Vérifier que l’état du dépôt source est intact et que les résultats sont consultables.
3. **Jalons 4–6, contexte et diagnostic.** Collecter les exigences et les preuves, expurger le contexte, brancher les trois fournisseurs et valider le failover. Vérifier les diagnostics et l’abstention sur une fixture externe et sur le benchmark.
4. **Jalons 7–8, réparation contrôlée et CLI Python.** Générer et présenter le patch, enregistrer l’approbation, valider dans le workspace et produire les rapports Markdown/JSON. Démontrer de bout en bout une réparation et une abstention sur des projets Python indépendants du corpus, puis relire leur historique après redémarrage.
5. **Jalons 9–12, extension.** Reprendre les adaptateurs et fixtures Java après validation du parcours Python. Ajouter la prise en charge Maven/Gradle et la validation des patchs, puis connecter FastAPI et React aux services et à l’historique. Finaliser la documentation et la démonstration reproductible.

## 7. Vérifications exécutées

Commandes depuis la racine du dépôt sur Windows, dans l’environnement virtuel existant. Les vérifications utilisent Python 3.13.2, pytest 9.1.1 et Git 2.47.0. Le JDK 17 est détecté. Maven et Gradle sont absents du `PATH`.

```powershell
$python = '.\.venv\Scripts\python.exe'
& $python -B -c "import testrepair, testrepair.cli, contracts.models"
& .\.venv\Scripts\testrepair.exe --help
& $python -B -m pip check
& $python -B -m pytest -q -p no:cacheprovider -ra
& $python -B -m testrepair.cli verify
& $python -B handoff/partie-a/verify.py
```

- **Import, CLI et dépendances.** L’import des modules du dépôt et `testrepair --help` aboutissent. `pip check` signale des dépendances cohérentes.
- **Suite pytest.** 245 tests réussis, 2 tests d’intégration Java ignorés faute de Maven sur le `PATH`. Le contrôle statique et les tests de garde-fou Spring du dossier de travail font partie de la suite. La CI Windows/Ubuntu en Python 3.11 et 3.12, le build Java et les appels LLM réels restent hors des vérifications de cet audit. [Tests Maven](../tests/integration/test_multilanguage.py#L14)
- **Vérification du corpus.** 12 cas sur 12 avec code `0` sur `before`, puis un échec attendu sur `after`. S04 et S05 ont un code de collecte `2`. Les contrôles indépendants de la partie A aboutissent. [Contrôles des références](../handoff/partie-a/verify.py)
- **Essai CLI simulé.** `testrepair run S01 --backend simulated --results <dossier-temporaire> --max-attempts 1` donne `test_obsolete` et `tests_passed`. Sur la version cible, le compteur passe d’un test réussi et un échec à deux tests réussis après patch. `summary <dossier-exécution>` relit le résultat. Les sorties, le diff et le journal sont produits dans le dossier temporaire.
- **Essai hors corpus.** Avec une fixture pytest minimale dans un répertoire temporaire contenant des espaces, `detect <chemin>` et `analyze <chemin>` renvoient `2` (sous-commandes inconnues), et `run <chemin>` renvoie `2` (identifiant `Snn` attendu).

**Bilan.** L’application existante est importable et ses tests de base s’exécutent. Le Jalon 0 a produit ce rapport d’audit et les décisions de migration. Les nouveaux contrats Pydantic, la configuration centralisée et le stockage SQLite restent à implémenter. La reprise commence par l’infrastructure et la persistance du Jalon 1.
