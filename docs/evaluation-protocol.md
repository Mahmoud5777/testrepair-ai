# Protocole d'évaluation

La vérité terrain est stockée dans `evaluation/labels.json`, séparément des contextes envoyés au modèle.
M1 mesure les réparations correctes sur les cas obsolètes.
M2 mesure les fausses réparations sur les cas de bug.
M3 mesure l'exactitude du diagnostic sur les cas déterminés (obsolètes + bugs).
M4 mesure l'abstention appropriée sur les cas ambigus.
Les effectifs sont petits (6, 4 et 2 au total du projet) : les résultats sont descriptifs et non généralisables.
Un statut technique vert ne prouve pas la correction sémantique.
