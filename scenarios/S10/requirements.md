# S10 – Double retour d'un même emprunt

## Règle métier
Un retour n'est autorisé que pour un emprunt actif (MET-05 et MET-06).
Le premier retour augmente le stock disponible d'une unité. Un second retour
du même emprunt doit être refusé et ne doit pas modifier le stock.

## Contexte de l'évolution
La version `after` a introduit une régression : elle crédite le stock même si
l'emprunt a déjà été retourné. Les tests de non-régression doivent rester actifs.
