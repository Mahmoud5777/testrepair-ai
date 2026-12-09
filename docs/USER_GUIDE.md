# Analyser et réparer un projet

## Démonstration du tableau de bord

Après avoir démarré l’API et Vite, génère un petit projet dans un répertoire vide situé hors du stockage TestRepair. Exemple PowerShell depuis la racine.

~~~powershell
$demo = Join-Path $env:TEMP ("testrepair-demo-" + [guid]::NewGuid().ToString("N"))
.\.venv\Scripts\python.exe examples/dashboard_demo.py $demo
~~~

1. Ouvre `http://127.0.0.1:5173` et clique sur **Nouvelle analyse**.
2. Colle le chemin affiché et clique sur **Détecter le projet**. La fixture utilise pytest et deux tests dans `checks`.
3. Conserve **Déterministe local** et la proposition de correctif. Autorise l’exécution de la fixture puis clique sur **Lancer l’analyse**.
4. L’onglet **Exécution** indique un échec et un succès. Dans **Diagnostic**, ouvre les preuves et l’exigence qui fixe le résultat attendu.
5. Dans **Correctifs**, examine le diff de `billing/fees.py` qui remplace le retour `1` par `2`. Tu peux rejeter ou approuver le diff. Après approbation, choisis **Appliquer à la copie**, puis **Lancer la validation**. Les tests ciblés et la suite complète doivent réussir.
6. Dans **Rapport et artefacts**, exporte le Markdown, le JSON ou les artefacts. **Historique** permet de retrouver l’analyse après redémarrage et de la filtrer par projet ou par état.

La détection montre la racine Git lorsqu’elle diffère du chemin saisi. Si le dossier temporaire se trouve lui-même dans un dépôt, tu peux initialiser un dépôt distinct dans la fixture générée avec `git -C $demo init --quiet`. Si le stockage actif se trouve dans cette racine, choisis un dossier de stockage hors du dépôt via **Paramètres** et redémarre l’API. Pour un projet Git, les références de base et de tête pilotent le diff. Le comparatif des tests peut utiliser une exécution de référence enregistrée pour ce projet. [Installation](INSTALLATION.md) · [Déploiement Docker](DOCKER.md)

## Analyser un projet Java

Dans **Nouvelle analyse**, utilise le chemin local d’un projet JUnit 5. La détection propose les métadonnées du JDK et de l’outil de build. Pour un dépôt avec Maven et Gradle, sélectionne explicitement l’outil avant la détection. Garde la sélection JUnit vide pour la suite par défaut, ou saisis un sélecteur tel que `lab.BillingTest`. Les caches de build et le JDK doivent convenir au projet.

~~~powershell
$project = Read-Host 'Chemin du projet Java de confiance'
testrepair doctor $project
testrepair analyze $project --build-tool maven --java-test lab.BillingTest
~~~

L’analyse et la validation utilisent des copies. Pour une copie appliquée d’un projet Java, la validation ajoute une étape de compilation. [Adaptateur Java](JAVA_ADAPTER.md) · [Validation Java](JAVA_VALIDATION.md)

## Parcours CLI Python

Installe TestRepair AI dans son environnement virtuel. Le projet cible doit disposer d’un interpréteur, de pytest et de ses propres dépendances. Choisis un projet dont tu acceptes d’exécuter le code avec les droits de ton compte. [Installation](INSTALLATION.md) · [Sécurité](SECURITY.md)

## Vérifier et détecter

Avec le venv TestRepair activé, lance les commandes depuis le dossier de ton choix. Renseigne un chemin de stockage hors du projet cible et de son éventuel dépôt Git.

```powershell
$project = Read-Host 'Chemin du projet Python de confiance'
$storage = Join-Path $env:LOCALAPPDATA 'TestRepairAI'
testrepair doctor $project --storage-dir $storage
testrepair detect $project
testrepair inspect $project --storage-dir $storage
```

`inspect` enregistre une inspection en attente. Le lancement de pytest crée un autre identifiant. Sans Git, le rapport indique la provenance historique indisponible ou la confiance réduite. Dans un dépôt avec des modifications locales, l’analyse prend les fichiers actuels, y compris les fichiers non suivis admis par les règles d’exclusion. [Inspection et provenance](PROJECT_INSPECTION.md) · [Workspace](CONTROLLED_WORKSPACE.md)

## Enregistrer et lire un échec

```powershell
testrepair analyze $project --storage-dir $storage
$analysisId = Read-Host "analysis_id renvoyé par analyze"
testrepair history --origin external --limit 10 --storage-dir $storage
testrepair diagnose $analysisId --summary --storage-dir $storage
testrepair report $analysisId --format markdown --storage-dir $storage
```

`analyze` copie les fichiers, collecte les tests, les exécute et persiste leurs résultats et le diagnostic. Fournis `--python` si le projet requiert un interpréteur précis. Un code de sortie `1` accompagnant `tests_failed` signifie que pytest a reproduit l’échec. Après avoir quitté le terminal, réactive le venv et utilise le même stockage et le même identifiant pour relire l’analyse. [Référence CLI](CLI_REFERENCE.md)

Pour un changement de comportement documenté, exécute la version de référence puis la version cible et passe l’identifiant de la première exécution à `--base-analysis-id`. Une exigence lisible dans `README.md` ou dans un fichier couvert par `--requirements-glob` peut compléter les preuves. Si le rapport est sain, passe directement à l’export. [Diagnostic des échecs](FAILURE_DIAGNOSIS.md)

## Examiner, approuver et valider

```powershell
testrepair patch generate $analysisId --storage-dir $storage
$patchId = Read-Host 'Identifiant numérique du patch proposé'
testrepair patch review $patchId --storage-dir $storage
```

En cas d’abstention, consulte le rapport et la preuve qui manque. Si une proposition existe, choisis `patch reject` ou, après revue du diff, procède à l’approbation et à l’application dans la copie. L’option `--trust-project` est requise pour lancer le code de validation.

```powershell
testrepair patch approve $patchId --storage-dir $storage
testrepair patch apply $patchId --storage-dir $storage
testrepair validate $patchId --trust-project --storage-dir $storage
```

Vérifie le résultat du test ciblé, celui de la suite complète et les régressions détectées. Si le fichier original a changé depuis le diagnostic, crée une nouvelle analyse et examine un nouveau diff.

## Exporter les preuves

```powershell
$reportDir = Join-Path $env:TEMP "TestRepair report $analysisId"
testrepair report $analysisId --output-dir $reportDir --storage-dir $storage
```

Le dossier exporté contient le rapport Markdown, le rapport JSON, le diagnostic et la validation. Pour une proposition disponible, le bundle comprend aussi le diff. Pour vérifier le fichier indépendamment du rapport, exporte le diff dans un nouveau fichier.

```powershell
$diffFile = Join-Path $env:TEMP "TestRepair patch $patchId.diff"
testrepair patch export $patchId --output $diffFile --storage-dir $storage
```

Pour interrompre une analyse ou une validation en cours, utilise `Ctrl+C` dans son terminal. [Dépannage](TROUBLESHOOTING.md)
