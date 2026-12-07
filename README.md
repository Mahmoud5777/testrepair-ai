# TestRepair AI

TestRepair AI analyse les échecs de tests provoqués par une évolution logicielle. Il détermine si le test est obsolète (`test_obsolete`), si le produit présente un défaut probable (`bug_probable`) ou si les informations disponibles laissent le cas ouvert (`incertain`). Un diagnostic de test obsolète peut conduire à un diff limité aux tests existants et à une nouvelle exécution de pytest.

## Architecture

| Composant | Responsabilité |
|---|---|
| `scenarios/S01` à `S12` | Exigences, versions initiale et cible, anciens tests et manifeste des fichiers modifiables |
| `src/testrepair/pipeline` | Copies de travail, diff Git des sources, pytest, contrôle et application du diff de test, preuves par tentative |
| `src/testrepair/ai` | Prompts P1 et P2, contrat JSON, mode simulé et API Chat Completions compatible OpenAI |
| `contracts` | Schémas JSON et objets échangés entre pipeline, analyse et rapports |
| `evaluation` et `handoff/partie-a` | Labels, références indépendantes, diffs de référence et protocole de comparaison |

P1 fournit le contexte et les règles de décision. P2 ajoute une vérification des preuves, des assertions et de l’abstention. Les deux variantes reçoivent les exigences, le diff source et les sorties de pytest. Les labels et les références interviennent lors de l’évaluation. [Architecture détaillée](docs/architecture.md) · [Protocole](docs/evaluation-protocol.md)

## Installation et validation sous PowerShell

Python 3.11 ou supérieur et Git sont requis. Depuis la racine du dépôt :

```powershell
python -m venv .venv
$python = ".\.venv\Scripts\python.exe"
& $python -m pip install -r requirements.txt
& $python -m pip install --no-build-isolation --no-deps -e .
& $python -m pytest -q
& $python -m testrepair.cli verify
& $python handoff/partie-a/verify.py
```

L’installation fournit aussi la commande `testrepair`. Pour vérifier un seul scénario, utiliser `testrepair verify S04`. Les commandes Linux et macOS sont documentées dans le guide. [Installation](docs/installation.md) · [Contrats](contracts/README.md)

## Démonstration locale

```powershell
testrepair run S04 --variant P1 --results results/demo-s04
testrepair run-all --variant P1 --results results/demo-v1/P1 --max-attempts 1
testrepair run-all --variant P2 --results results/demo-v1/P2 --max-attempts 1
testrepair report --results results/demo-v1 --labels evaluation/labels.json --output reports/demo-v1
```

Utiliser un dossier neuf pour chaque démonstration complète. Le mode simulé fournit des réponses déterministes. `verify` exerce les anciens tests sur les deux instantanés. `run` exerce le parcours complet, y compris le garde-fou et la réexécution effective de pytest après application.

## Campagne Groq

Le script de campagne cible `https://api.groq.com/openai/v1` et `openai/gpt-oss-20b`. Charger `GROQ_API_KEY` dans l’environnement du processus avant l’exécution, via votre mécanisme habituel de gestion des secrets. `TESTREPAIR_API_KEY` permet aussi de fournir l’identifiant explicitement au client compatible.

```powershell
.\01-campagne-ia\Run-Campaign.ps1 -Plan
.\01-campagne-ia\Run-Campaign.ps1 -Scenario S04 -Variant P1,P2
.\01-campagne-ia\Run-Campaign.ps1
.\02-revue-patches\Generate-Report.ps1
```

Le dossier de campagne conserve une sélection explicite des résultats, les diagnostics fournisseur, les réponses expurgées disponibles, `proposal.diff`, `applied.diff` et les sorties de pytest. Les cas terminés sont repris depuis cette sélection. Les résultats de validation de la version détaillent la campagne réelle qui reste à exécuter et les preuves Groq historiques disponibles. [Campagne](01-campagne-ia/README.md) · [Revue des patches](02-revue-patches/README.md) · [Préparation Git et ZIP](03-cloture-github/README.md)

## Résultats

La validation hors ligne couvre les douze scénarios. Pour chaque prompt, les six tests obsolètes sont réparés dans la démonstration, les quatre défauts donnent un diagnostic sans patch et les deux cas ambigus donnent une abstention. Le relevé Groq historique sélectionne 12 exécutions par variante. P1 compte deux réparations validées, deux patches rejetés et huit erreurs fournisseur. P2 compte une réparation validée et onze erreurs fournisseur. [Rapport de validation](docs/validation-v1.md) · [Campagne Groq historique](reports/ai/campaign_report.md)
