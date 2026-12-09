# Détection des projets Python et Java avec inspection Git

`detect` et `inspect` acceptent un chemin local, absolu ou relatif, depuis le dossier de travail choisi. Entourer de guillemets les chemins Windows qui contiennent des espaces ou des caractères spéciaux.

```powershell
testrepair detect 'C:\Projects\my-python-app'
testrepair inspect 'C:\Projects\my-python-app' --storage-dir "$env:LOCALAPPDATA\TestRepairAI"
testrepair inspect 'C:\Projects\my-python-app' --base 'HEAD~1' --head 'HEAD' --storage-dir "$env:LOCALAPPDATA\TestRepairAI"
```

## Détection Python

La sortie JSON indique le langage, le framework de tests, le gestionnaire de dépendances, les répertoires de source et de tests ainsi que les fichiers de configuration détectés. Les marqueurs incluent `pyproject.toml`, `requirements.txt`, `setup.py`, `setup.cfg`, `tox.ini`, `.python-version`, `src/` et `tests/`. Les fichiers d’uv, Poetry, PDM et Pipenv aident à identifier le gestionnaire.

`python_version` provient de `.python-version` ou de `pyvenv.cfg` dans un environnement virtuel local. `requires_python` est la contrainte déclarée par le projet. La lecture est statique. Les règles de sélection de configuration correspondent aux fichiers reconnus par pytest, et seules les entrées `testpaths` existantes et contenues dans le projet sont retenues.

## Détection Java

Pour Java, le détecteur reconnaît les descripteurs Maven et Gradle sans interpréter le build. Une sélection explicite via `--build-tool` est possible sur un projet mixte. L’exécution délègue la disposition des sources et des tests au build du projet. [Configuration Java du workspace](CONTROLLED_WORKSPACE.md#java)

## Inspection Git

La section `git` contient la branche courante, le commit `HEAD` et jusqu’à dix commits récents. `--head` sélectionne le commit cible de la comparaison et vaut `HEAD` par défaut. `--base` sélectionne le commit de référence et vaut par défaut le premier parent du commit cible, s’il est disponible. Les références résolues sont enregistrées sous forme d’identifiants de commit.

Les modifications indexées et les modifications de l’arbre de travail apparaissent dans `local_changes` avec leurs statuts respectifs. Les fichiers non suivis et ignorés sont listés séparément. Depuis un sous-dossier, ces listes et la comparaison se limitent au sous-dossier demandé. Leurs chemins sont relatifs à la racine Git. La découverte d’un dépôt parent respecte `GIT_CEILING_DIRECTORIES` lorsque la variable est configurée. L’inspection lit les commits locaux et préserve l’index et les fichiers.

Un projet Python sans Git est enregistré avec l’état `not_git`, une comparaison indisponible et `confidence_reduced` à `true`. Un dépôt neuf ou inaccessible peut fournir un état partiel. Une référence explicite introuvable dans un dépôt lisible renvoie `invalid_reference` et un code de sortie `1`.

## Retrouver une inspection

Une inspection Python crée une analyse `external` au statut `pending` et renvoie son identifiant. Les métadonnées détectées, l’état Git, les fichiers modifiés et les références résolues restent consultables dans le même stockage SQLite que les analyses du benchmark. Le répertoire de stockage doit être situé hors du projet et de son dépôt Git.

```powershell
testrepair history --storage-dir "$env:LOCALAPPDATA\TestRepairAI"
$analysisId = Read-Host 'Identifiant indiqué par history'
testrepair show $analysisId --storage-dir "$env:LOCALAPPDATA\TestRepairAI"
```

## Limites

- La détection utilise les déclarations statiques et un échantillon borné de fichiers Python. La configuration dynamique, les environnements gérés hors du projet et les chemins de test qui demandent une expansion peuvent rester indéterminés.
- Les hunks décrivent les deux commits. Le détail des lignes est limité aux sources Python ordinaires et passe par le masquage des identifiants sensibles. Les fichiers de configuration conservent les coordonnées des hunks. Les changements locaux sont relevés par leur statut Git.
- Le contenu des sous-modules fait l’objet d’un dépôt séparé. Les filtres externes, l’exécution du moniteur de fichiers et les accès distants sont désactivés pendant l’inspection. Les réponses Git sont plafonnées à 2 Mio par commande et les gros diffs peuvent se limiter aux chemins.
- `run-project --workspace copy` copie les fichiers présents au moment du lancement et peut enregistrer les résultats dans le même historique. [Workspace contrôlé](CONTROLLED_WORKSPACE.md) · [Configuration du stockage](DATA_STORAGE.md)
