# TestRepair AI

TestRepair AI analyse les tests qui échouent après une évolution du code. Le pipeline exécute pytest, construit le diff Git et demande un diagnostic au service IA. Il contrôle les propositions de correction des tests et journalise leur réexécution. L’évaluation utilise les résultats et des références indépendantes.

## Installer et vérifier

Depuis la racine du dépôt, avec Python 3.11 ou plus récent et Git.

```powershell
python -m venv .venv
.venv/Scripts/python.exe -m pip install -r requirements.lock
.venv/Scripts/python.exe -m pip install --no-build-isolation --no-deps -e .
.venv/Scripts/python.exe -m pytest -q
.venv/Scripts/testrepair.exe verify
```

`verify` confirme que les anciens tests des 12 scénarios passent sur la version initiale et échouent sur la version cible.

## Utiliser la commande

La commande `testrepair` s’installe avec le paquet. Elle utilise Git et pytest pour analyser les scénarios fournis dans le dépôt. Après installation, utiliser `--scenarios` pour indiquer le dossier de scénarios lorsque la commande est lancée ailleurs. Chaque scénario décrit les versions avant et après, les tests et les exigences.

- `verify` vérifie que les anciens tests passent sur la version initiale et échouent sur la version modifiée.
- `run` exécute un scénario et `run-all` enchaîne tout le corpus.
- `report` compare les résultats P1 et P2 et exporte une synthèse en JSON, CSV et Markdown.

[Organisation des scénarios](docs/scenarios.md) · [Installation et utilisation hors du dépôt](docs/installation.md)

## Démonstration hors ligne

```powershell
.venv/Scripts/testrepair.exe run-all --variant P1 --results results/demo/P1
.venv/Scripts/testrepair.exe run-all --variant P2 --results results/demo/P2
.venv/Scripts/testrepair.exe report --results results/demo --labels evaluation/labels.json --output reports/demo
```

Le fournisseur simulé utilise des réponses programmées et passe par les prompts et le parseur du service IA. Il permet de vérifier le pipeline et le rapport des 24 exécutions. Les réparations passent d’abord par le statut `pending_review` dans le rapport. Consulter le [protocole de campagne et de revue](docs/experimentation-b8.md) pour évaluer ces réparations. Les résultats simulés servent à la démonstration technique.

## Campagne avec un modèle

Configurer `TESTREPAIR_API_KEY` dans l’environnement. Le fournisseur est compatible avec l’API Chat Completions. `TESTREPAIR_MODEL` définit le modèle par défaut, et `TESTREPAIR_BASE_URL` permet de préciser une autre URL de fournisseur.

```powershell
.venv/Scripts/testrepair.exe run S01 --backend ai --variant P1 --results results/ai-check
.venv/Scripts/testrepair.exe run-all --backend ai --variant P1 --results results/ai/P1
.venv/Scripts/testrepair.exe run-all --backend ai --variant P2 --results results/ai/P2
.venv/Scripts/testrepair.exe report --results results/ai --labels evaluation/labels.json --output reports/ai
```

Utiliser un dossier de résultats neuf pour chaque campagne. [Installation et lecture des traces](docs/installation.md) · [Architecture](docs/architecture.md) · [Contrat d’intégration](contracts/README.md) · [Références de la partie A](handoff/partie-a/README.md)

## Plan de finalisation

[Plan final de stabilisation et de remise](docs/plan-final.md)
