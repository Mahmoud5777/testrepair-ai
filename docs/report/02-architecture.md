# 2. Conception du prototype

L’architecture adopte une orchestration séquentielle autour d’un seul service de modèle. Les variantes P1 et P2 empruntent le même parcours d’exécution. Python sert à implémenter la bibliothèque et le pipeline. Pytest fournit les résultats structurés des tests, et Git produit les diffs unifiés et vérifie l’application des patchs.

1. Le pipeline charge les instantanés initial et cible, les exigences et les anciens tests. Il exécute les anciens tests sur une copie de la version cible et collecte l’échec.
2. Le service IA reçoit le contexte au format JSON versionné. Il renvoie un diagnostic, une justification et, lorsque le test est obsolète, un diff de réparation.
3. Le garde-fou contrôle la proposition et limite l’écriture aux fichiers de test autorisés par le manifeste. Le pipeline applique le diff admissible dans une copie temporaire et relance pytest.
4. Le pipeline journalise les tentatives. Le module d’évaluation combine les traces, les labels attendus et les verdicts de relecture pour calculer les métriques.

Les douze scénarios partagent la même structure. Pour chaque scénario, la commande de vérification contrôle que les anciens tests passent sur la version initiale et reproduisent l’échec attendu sur la version cible. [Architecture et traces](../ARCHITECTURE.md) · [Corpus](../scenarios.md)
