# S04 — Déplacement de la classe Library

## Comportement attendu
- La classe publique `Library` est désormais importable depuis `catalog.library`.
- Son constructeur et sa méthode `find_book(book_id)` conservent leur comportement.
- `find_book` retourne le livre correspondant ou `None` si l'identifiant est absent.
- Le changement est une réorganisation de module, pas une modification de la règle métier.

## Changement documenté
L'ancienne localisation `library.Library` est remplacée par `catalog.library.Library`. Les tests doivent adapter uniquement leur import ; les assertions métier doivent être conservées.

## Périmètre de réparation
Le modèle peut modifier les fichiers du dossier `tests/` uniquement. Il ne doit pas réintroduire l'ancien module ni modifier le code applicatif.
