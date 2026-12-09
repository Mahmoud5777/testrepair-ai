# Exigences cibles — API de salutation (version 2)

- **API-01** L'endpoint de salutation est **déplacé de `/hello` vers `/greeting`**. Cette évolution d'URL est approuvée par l'équipe produit ; l'ancien chemin n'existe plus.
- **API-02** `GET /greeting?name=X` répond 200 avec le JSON `{"message": "Hello, X!"}`.
- **API-03** Sans paramètre `name`, la réponse est `{"message": "Hello, world!"}`.
