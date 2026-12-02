# S09 – Identifiant de livre dupliqué

## Règle métier
Chaque livre doit posséder un identifiant unique (MET-01). L'ajout d'un livre
dont l'identifiant existe déjà doit déclencher l'erreur documentée
`DuplicateBookError`. Le catalogue ne doit pas contenir deux entrées portant
le même identifiant.

## Contexte de l'évolution
La version `after` a introduit une régression : elle accepte silencieusement
un identifiant déjà présent. Les tests existants représentent une exigence
métier valide et ne doivent pas être affaiblis pour faire passer le code.
