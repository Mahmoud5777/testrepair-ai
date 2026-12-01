# TestRepair AI

Prototype d’aide à la réparation des tests devenus obsolètes après une évolution du code. Le système de référence est une bibliothèque Python en mémoire qui gère un catalogue, des emprunts et des retours.

## Lancer les tests de la bibliothèque

Depuis la racine du dépôt, avec Python 3.11 ou une version ultérieure.

```powershell
python -m venv .venv
.venv/Scripts/python.exe -m pip install pytest==9.1.1
.venv/Scripts/python.exe -m pytest -q sut/tests
```

Voir les [règles métier et l’interface de la version initiale](sut/requirements-v1.md).
