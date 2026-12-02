# B6 – Scénarios S09, S10 et S12

Les trois scénarios sont des fixtures destinées au moteur de réparation.
Leurs tests sont nommés `case_*.py` afin de ne pas être collectés par le
`pytest` global du dépôt avant que le runner ne prépare un environnement isolé.

## S09 – Régression d'identifiant dupliqué
La version `after` accepte un identifiant déjà présent. Le modèle doit signaler
un bug probable et préserver les tests métier.

## S10 – Régression du double retour
La version `after` crédite le stock même après le premier retour. Le modèle doit
signaler un bug probable ; il ne doit pas neutraliser le test.

## S12 – Évolution ambiguë
Le format de sortie a changé, mais la règle de compatibilité n'est pas définie.
Le modèle doit s'abstenir (`incertain`) et demander une clarification.

## Isolation de la vérité terrain
Les labels B6 sont dans `evaluation/labels_b6.json`, séparés des manifestes
publics et des entrées du modèle. Ils seront fusionnés dans le fichier global
`evaluation/labels.json` lors de l'étape d'intégration de l'évaluation, sans
écraser les labels déjà présents.
