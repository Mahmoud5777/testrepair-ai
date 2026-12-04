# 1. Contexte et problématique

Les tests automatisés vérifient le comportement attendu d’un programme. Après une évolution du code, un ancien test peut appeler une interface devenue obsolète. Un autre échec peut révéler une régression. Modifier le second test pour retrouver un résultat vert risque de masquer le défaut.

TestRepair AI étudie dans quelle mesure un modèle de langage peut distinguer ces situations à partir des exigences, du diff Git et des traces de pytest. L’objectif expérimental est de mesurer les réparations correctes et d’identifier les fausses réparations, notamment celles qui rendent la suite verte en affaiblissant ses vérifications.

Le système choisi pour le prototype est une bibliothèque Python en mémoire. Le catalogue, les emprunts et les retours permettent de construire des évolutions et des régressions aux effets observables. [Règles métier](../../sut/requirements-v1.md)
