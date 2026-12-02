# Correctif B5 — Isolation des tests de scénarios

Les fichiers de tests de scénarios sont renommés `case_*.py` au lieu de `test_*.py`.
Cela évite que pytest les collecte automatiquement pendant la suite globale du projet :
ils sont des fixtures d'entrée du moteur de réparation, pas des tests de l'application TestRepair AI.

Le runner pourra toujours les exécuter en passant explicitement le chemin du fichier à pytest,
après avoir préparé le `PYTHONPATH`/répertoire source correspondant à l'état `before` ou `after`.
