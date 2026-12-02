# S06 — Limite maximale des emprunts actifs

## Comportement attendu
- Un membre peut avoir au maximum cinq emprunts actifs.
- Les cinq premiers emprunts sont acceptés si les livres sont disponibles.
- Le sixième emprunt actif est refusé avec `LoanLimitExceeded`.
- Un emprunt refusé ne doit pas être ajouté à la liste des emprunts actifs.

## Changement documenté
La limite contractuelle passe de trois à cinq emprunts actifs. Le test qui attend un refus au quatrième emprunt est obsolète. Le test doit être adapté pour accepter le cinquième et continuer à refuser le sixième.

## Périmètre de réparation
Le modèle peut modifier les tests uniquement. Il doit préserver la vérification de la limite et le cas négatif au-delà de cinq.
