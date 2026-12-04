# S05 — Exception documentée pour un livre absent

## Comportement attendu
- Une recherche d'un identifiant de livre inexistant lève `UnknownBookError`.
- `UnknownBookError` est l'exception publique documentée pour ce cas.
- La recherche d'un livre existant continue de retourner le livre.
- Les autres erreurs de validation ne doivent pas être transformées en `UnknownBookError`.

## Changement documenté
Le contrat public a remplacé `BookNotFoundError` par `UnknownBookError`. Le test de non-existence est donc obsolète uniquement quant au type d'exception attendu.

## Périmètre de réparation
Le modèle peut mettre à jour le test concerné dans `tests/` uniquement. Il doit conserver le scénario négatif et vérifier que l'exception est levée.
