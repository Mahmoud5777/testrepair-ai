# Diagnostic des échecs pytest

`diagnose` travaille sur des résultats déjà enregistrés par `run-project --persist` ou par une commande du benchmark avec persistance. Par défaut, la commande choisit la dernière exécution `head`. `--execution-id` permet de choisir une autre exécution depuis les identifiants affichés par `show`. Le diagnostic lit aussi les observations JUnit enregistrées par le workspace Java. L’analyse statique présentée dans ce guide concerne Python. [Workspace contrôlé](CONTROLLED_WORKSPACE.md)

```powershell
$storage = "$env:LOCALAPPDATA\TestRepairAI"
testrepair run-project "C:\Projects\my-python-app" --workspace copy --diagnose --storage-dir $storage
$analysisId = Read-Host 'Identifiant de l’analyse'
testrepair diagnose $analysisId --summary --storage-dir $storage
testrepair report --analysis-id $analysisId --storage-dir $storage
testrepair show $analysisId --storage-dir $storage
```

`run-project --diagnose` enregistre l’exécution et renvoie le rapport dans `diagnostic_report`. `diagnose` affiche le JSON par défaut. L’option `--summary` affiche un résumé lisible et enregistre le même rapport détaillé, consultable avec `report --analysis-id` ou `show`. Diagnostiquer à nouveau une exécution met à jour son rapport et conserve les identifiants des diagnostics correspondant aux mêmes observations. [Stockage SQLite](DATA_STORAGE.md)

## Faits et hypothèses

Pour les exécutions Python persistées, le worker pytest relève les résultats et tracebacks et capture des extraits autour des emplacements signalés. Pour une égalité simple prise en charge, il relève les valeurs comparées par pytest et rattache l’appel à sa fonction dans le projet. Les extraits indiquent le fichier relatif et les lignes. Le contexte d’exécution est enregistré dans un fichier d’artefact lié à l’exécution. Le service vérifie son appartenance et son empreinte lors de la lecture.

Le rapport présente le catalogue de faits dans `diagnostics[].evidence`. Les références y lient l’assertion, les extraits, les exigences et les résultats comparés lorsqu’ils existent. Les hypothèses sont dans `diagnostics[].contract.hypotheses`. L’analyse technique des anciens enregistrements peut s’appuyer sur les fichiers encore disponibles au moment de la consultation. La conclusion métier s’appuie sur les observations capturées avec l’exécution. [Inspection Git](PROJECT_INSPECTION.md)

## Exigences documentées

Une exécution Python persistée capture les extraits documentaires avant de lancer pytest. En mode copie, la lecture se fait dans le workspace et le rapport conserve le chemin dans le projet d’origine, le titre de section et les lignes de chaque extrait. L’identifiant dépend du chemin relatif, de la section et du texte normalisé. Il reste stable si un extrait est déplacé dans la même section.

Le collecteur cherche des extraits Markdown et texte UTF-8 dans les README, fichiers de spécification et espaces documentaires usuels. `--requirements-glob` remplace les motifs par défaut. Tu peux répéter l’option avec des motifs relatifs tels que `"product notes/**/*.md"` ou `"SPEC.md"`. Les extraits sont heuristiques. La collecte borne le parcours, la taille des documents et le nombre d’extraits, et écarte les liens, répertoires générés et contenus sensibles reconnus. Le champ `requirements.status` signale une absence de preuves métier. pytest s’exécute dans ce cas.

Le moteur peut vérifier un exemple explicite avec le nom qualifié de la fonction, des arguments scalaires littéraux et un résultat scalaire. Les valeurs et les arguments doivent correspondre à l’égalité observée. Deux formulations reconnues dans la documentation sont illustrées ci-dessous.

```markdown
## Exigences

- `catalog.label('ada')` doit renvoyer `'ADA'`.
- `catalog.label('ada') == 'ADA'`
```

Les exigences uniquement rédigées en prose et les assertions qui passent par des objets, des valeurs calculées ou des appels indirects peuvent laisser la conclusion à `uncertain`. La capture est bornée à 48 observations d’échec, avec des extraits de sept lignes au maximum. Le rapport précise les preuves manquantes pour chaque cas concerné.

## Comparer deux exécutions pytest enregistrées

Exécute les tests avec `run-project --workspace copy --persist` à chacun des deux états du même projet. Utilise la même sélection, le même interpréteur et les mêmes exclusions. `diagnose` associe les deux analyses à partir de leurs identifiants.

```powershell
testrepair diagnose $headAnalysisId --base-analysis-id $baseAnalysisId --storage-dir $storage
```

La comparaison vérifie que les deux résultats proviennent de copies avec un état Git propre observé, que la base correspond au premier parent capturé pour head et que les versions de Python et pytest concordent. Elle rapproche les résultats lorsque le nom du test et sa classe forment une paire unique dans chaque exécution. `comparison.transitions` résume les quatre transitions et `comparison.diff` conserve le diff Git borné. `comparison.requirements_changes` réunit les extraits documentaires ajoutés et retirés.

Le rapport signale une base manquante, un dépôt sans historique, un arbre sale ou une preuve illisible. Un passage de `passed` à `failed` établit un changement de résultat. La qualification métier exige un lien vérifié avec l’exigence et le comportement. La copie reflète les fichiers de travail, qui peuvent inclure des fichiers ignorés.

## Catégories et format du rapport

- `bug_probable` est étayé lorsque l’assertion correspond à une exigence applicable et que le résultat observé la contredit. Avec un seul état, la conclusion porte sur cet état et la confiance est réduite.
- `test_obsolete` est étayé lorsque l’assertion correspond à l’ancienne exigence, que le test réussissait en base et que le résultat actuel satisfait l’exigence modifiée. Les versions de l’exigence sont reliées au diff Git.
- `uncertain` indique le motif de l’abstention, les hypothèses, les preuves disponibles et ce qui manque pour conclure.
- `environment_error` est un statut technique avec une catégorie métier vide. Les erreurs de collecte et les dépendances manquantes qui empêchent la préparation d’un test sont prises en compte. Un rapport `no_failures` indique qu’aucun échec nécessitant un diagnostic a été enregistré.

`diagnostics[].contract` reprend ces décisions avec le comportement attendu et observé, les références, l’état examiné, la confiance justifiée et les limites. Pydantic valide le contrat `1.0` contre l’état et les preuves locaux. La relecture restitue le contenu historique enregistré, y compris le libellé `incertain`. [Contrat](../src/testrepair/analysis/diagnostic_contract.py)

## Mode IA

Le mode déterministe fonctionne localement. `--backend ai` demande un avis à Groq pour les échecs Python éligibles. `--ai-timeout` fixe le délai de la requête, et `--model` sélectionne un modèle Groq autorisé. Une réponse indisponible, invalide ou incomplète laisse le diagnostic déterministe décider des cas restants. [Configurer Groq](LLM_PROVIDERS.md)

```powershell
testrepair diagnose $analysisId --backend ai --ai-timeout 20 --storage-dir $storage
```

Pour les douze premiers cas admissibles, le prompt `python-diagnosis/3` fournit les catégories, les rôles, les transitions disponibles et les identifiants temporaires des preuves. Les exigences documentaires, les chemins, les noms des tests, les messages bruts, les logs et les extraits de code restent locaux. La réponse peut confirmer une catégorie étayée par le moteur, classer une hypothèse technique offerte ou s’abstenir. La confiance reste plafonnée par les preuves disponibles. [Prompt versionné](../src/testrepair/ai/prompts/diagnosis_v3.txt)

Une abstention `uncertain` valide est conservée et arrête la chaîne. Une réponse invérifiable, un fournisseur indisponible ou un délai dépassé déclenche l’essai suivant. Chaque fournisseur éligible est appelé au plus une fois. Le résultat déterministe s’applique aux cas sans décision valide. `advisor` et l’historique des appels donnent le modèle demandé, le modèle déclaré par la réponse lorsqu’il est disponible, les durées, les statuts et les données d’usage reçues.

Les tests automatisés injectent `FakeProvider` ou remplacent le transport HTTP par des réponses simulées. Ils couvrent aussi les décisions avec preuves invalides, le repli et l’abstention. [Tests d’intégration](../tests/integration/test_python_diagnosis_engine.py) · [Validation du Jalon 6](PRE_MILESTONE_6_READINESS.md)

## Proposer une réparation

`patch generate` utilise un rapport enregistré et une nouvelle exécution persistée en mode copie qui possède les empreintes des fichiers observés. `bug_probable` peut produire une correction de source. `test_obsolete` peut produire une mise à jour de la valeur attendue si les exigences base/head la justifient. `uncertain` et les erreurs techniques donnent lieu à une décision d’abstention conservée dans l’historique.

Les anciens rapports restent consultables. Pour une proposition à partir d’un historique sans empreinte de copie, enregistre une nouvelle exécution complète en mode copie et relance le diagnostic. Une fois le diff proposé, l’opérateur le relit, l’approuve ou le rejette, puis choisit séparément son application et sa validation. [Commandes de réparation](CLI_REFERENCE.md)
