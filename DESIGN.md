# Design du dashboard

La surface principale est une console de revue en français. Elle privilégie les étapes observées, les tests en échec et les actions applicables à leur état. L’accueil résume l’activité, puis présente les analyses dans un tableau.

- Le thème sombre utilise un fond bleu nuit `#101827`, des surfaces `#162237` et une sélection pervenche `#AEBEFF`. Le thème clair reprend la même structure sur `#F5F8FC` avec un accent vert pétrole `#146C64`.
- Geist porte l’interface. IBM Plex Mono identifie les commandes, chemins et diffs. Instrument Serif distingue les titres du rapport.
- Le détail d’analyse présente les résultats, les preuves, le diff et la validation dans des vues liées. Les changements d’étape reposent sur l’état enregistré par le serveur.
- Les transitions durent environ 180 ms. Le mouvement réduit s’applique aux transitions et indicateurs. Les couleurs de statut sont accompagnées d’un libellé.
- Les actions nomment leur effet. « Approuver le correctif », « Appliquer à la copie » et « Lancer la validation » sont des décisions distinctes.

La direction a été choisie à partir du plan du Jalon 11 et des styles discutés avant l’implémentation. Le thème initial suit la préférence système.
