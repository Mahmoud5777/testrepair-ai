# TestRepair AI

TestRepair AI étudie la réparation de tests après une évolution du code. Le pipeline lance pytest, construit le diff Git, transmet le contexte à un composant d’analyse, contrôle les modifications proposées et relance la suite. Une bibliothèque Python sert de système sous test.

## Démonstration locale

Depuis la racine du dépôt avec Python 3.11 ou plus récent et Git sur le PATH. La démonstration utilise un fournisseur simulé et fonctionne hors ligne après l’installation des dépendances.

```powershell
python -m venv .venv
.venv/Scripts/python.exe -m pip install -r requirements.lock
.venv/Scripts/python.exe -m pip install --no-build-isolation --no-deps -e .
.venv/Scripts/python.exe -m pytest -q
.venv/Scripts/testrepair.exe verify
.venv/Scripts/testrepair.exe run-all --results results/demo
.venv/Scripts/testrepair.exe summary results/demo
```

Sur les six scénarios de la partie A, `verify` confirme que les anciens tests passent sur la version initiale et échouent sur la version cible. En mode simulé, S01, S02 et S03 donnent `tests_passed`. S07 et S08 donnent `no_patch` avec `bug_probable`, et S11 donne `no_patch` avec `incertain`. Pour rejouer un seul cas, lancer `.venv/Scripts/testrepair.exe run S01`.

## Projet et rapport

- [Installation sur Linux ou macOS, traces et dépannage](docs/installation.md)
- [Architecture et format d’un scénario](docs/architecture.md)
- [Contrat avec l’IA et l’évaluation](contracts/README.md)
- [Workflow Git du binôme](docs/git-workflow.md)
- [Règles métier de la bibliothèque](sut/requirements-v1.md)
- [Rapport — contexte](docs/report/01-context.md), [conception](docs/report/02-architecture.md) et [conclusion à compléter en binôme](docs/report/07-conclusion.md)
